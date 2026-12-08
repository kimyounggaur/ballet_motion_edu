"""Bake the arabesque corrective shape for the pilot body (glTF morph target = bind-space offsets, applied before skinning).

Target surface: Delta Mush (Mancewicz et al. 2014) of the skinned arabesque pose — smooth the posed mesh, then add back the rest
pose's own surface detail in local frames. This removes the fold that linear blend skinning makes where the pelvis and the lifted
thigh both pull on the skin, and keeps the buttock's shape. The correction is limited to a mask (the pelvis/thigh blend zone of the
working hip, back and side), and turned into bind-space offsets by inverting each vertex's blended skinning matrix:
    skinned(bind + d) = skinned(bind) + L d   ->   d = L^-1 (target - skinned(bind))
The left-leg shape is the mirror image (the fitted mesh is left/right symmetric).
usage: python3 -I corrective.py ballet_poses.json lower_body_v3.npz OUT.npz"""
import sys, json
import numpy as np
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from posing import Rig

POSE = 'P12_arabesque_top'
MUSH_ITERS, MUSH_LAMBDA = 60, 0.5      # how much of the posed surface is smoothed away (then the rest detail is added back)
MASK_DIFFUSE = 8                       # rings over which the mask is softened


def neighbours(n, tris):
    e = np.sort(np.r_[tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]], axis=1)
    e = np.unique(e, axis=0)
    nb = [[] for _ in range(n)]
    for a, b in e: nb[a].append(b); nb[b].append(a)
    return nb, e


def boundary(n, tris):
    cnt = {}
    for a, b, c in tris:
        for u, v in ((a, b), (b, c), (c, a)):
            k = (min(u, v), max(u, v)); cnt[k] = cnt.get(k, 0) + 1
    bd = np.zeros(n, bool)
    for (u, v), c in cnt.items():
        if c == 1: bd[u] = bd[v] = True
    return bd


def lap_matrix(nb, n):
    import scipy.sparse as sp
    rows, cols, vals = [], [], []
    for i, js in enumerate(nb):
        for j in js: rows.append(i); cols.append(j); vals.append(1.0 / len(js))
    return sp.csr_matrix((vals, (rows, cols)), shape=(n, n))


def smooth(X, A, pinned, iters, lam):
    S = X.copy()
    for _ in range(iters):
        S2 = S + lam * (A @ S - S)
        S2[pinned] = S[pinned]
        S = S2
    return S


def frames(S, tris, nb):
    fn = np.cross(S[tris[:, 1]] - S[tris[:, 0]], S[tris[:, 2]] - S[tris[:, 0]])
    vn = np.zeros_like(S)
    for k in range(3): np.add.at(vn, tris[:, k], fn)
    vn /= np.linalg.norm(vn, axis=1, keepdims=True) + 1e-15
    first = np.array([js[0] for js in nb])
    t = S[first] - S; t -= np.einsum('ij,ij->i', t, vn)[:, None] * vn
    t /= np.linalg.norm(t, axis=1, keepdims=True) + 1e-15
    b = np.cross(vn, t)
    return np.stack([t, b, vn], axis=2)               # columns: tangent, bitangent, normal


def mirror_map(P, tol=2e-4):
    from scipy.spatial import cKDTree
    d, j = cKDTree(P).query(P * np.array([-1, 1, 1]))
    return j, d


def bake(rig, pose_rot, pose_root, mask, iters=MUSH_ITERS, lam=MUSH_LAMBDA):
    P, tris = rig.P, rig.tris
    nb, _ = neighbours(len(P), tris)
    A = lap_matrix(nb, len(P)); pin = boundary(len(P), tris)
    S0 = smooth(P, A, pin, iters, lam); F0 = frames(S0, tris, nb)
    dlt = np.einsum('vji,vj->vi', F0, P - S0)                       # rest detail in local frames
    M = rig.vertex_mats(pose_rot, pose_root)
    X = np.einsum('vij,vj->vi', M[:, :, :3], P) + M[:, :, 3]
    S1 = smooth(X, A, pin, iters, lam); F1 = frames(S1, tris, nb)
    Q = S1 + np.einsum('vij,vj->vi', F1, dlt)                       # delta-mushed pose
    T = X + mask[:, None] * (Q - X)
    d = np.linalg.solve(M[:, :, :3], (T - X)[:, :, None])[:, :, 0]  # bind-space offsets
    return d, X, T


def make_mask(rig, side='R'):
    P, tris = rig.P, rig.tris
    nm = rig.names; W = np.zeros((len(P), len(nm)))
    for k in range(4): np.add.at(W, (np.arange(len(P)), rig.J4[:, k]), rig.W4[:, k])
    wT = sum(W[:, nm.index(f'{j}_{side}')] for j in ('Hip', 'HipMid', 'ThighTwist'))
    wP = W[:, nm.index('Pelvis')] + W[:, nm.index('Lumbar_L0')]
    tot = wT + wP
    blend = np.where(tot > 1e-6, 4 * wT * wP / np.maximum(tot, 1e-6) ** 2 * np.minimum(1, tot), 0)
    fn = np.cross(P[tris[:, 1]] - P[tris[:, 0]], P[tris[:, 2]] - P[tris[:, 0]])
    vn = np.zeros_like(P)
    for k in range(3): np.add.at(vn, tris[:, k], fn)
    vn /= np.linalg.norm(vn, axis=1, keepdims=True) + 1e-15
    ss = lambda a, b, x: (lambda u: u * u * (3 - 2 * u))(np.clip((x - a) / (b - a), 0, 1))
    back = ss(0.45, 0.0, vn[:, 2])                                   # facing back or sideways, not the front of the hip
    cut = P[:, 1].max()
    waist = ss(0.0, 0.04, cut - P[:, 1])                             # fades out before the open waist edge
    mid = ss(0.02, 0.045, np.abs(P[:, 0]))                           # leaves the gluteal cleft and the crotch to plain skinning
    m = np.clip(1.6 * blend, 0, 1) * back
    nb, _ = neighbours(len(P), tris)
    A = lap_matrix(nb, len(P))
    for _ in range(MASK_DIFFUSE): m = 0.5 * m + 0.5 * (A @ m)
    m = np.clip(m / max(m.max(), 1e-9), 0, 1)
    m = ss(0.05, 0.6, m) * waist * mid
    return m


def mirror_pose(names, rot, root):
    """the same pose with left and right swapped (reflection across x = 0)"""
    sw = lambda n: n[:-2] + '_L' if n.endswith('_R') else n[:-2] + '_R' if n.endswith('_L') else n
    perm = [names.index(sw(n)) for n in names]
    return [[rot[perm[i]][0], -rot[perm[i]][1], -rot[perm[i]][2], rot[perm[i]][3]] for i in range(len(names))], [-root[0], root[1], root[2]]


if __name__ == '__main__':
    rig = Rig(sys.argv[1], sys.argv[2])
    p = next(p for p in rig.src['test_poses'] if p['name'] == POSE)
    out = {}
    for side, (rot, root) in (('R', (p['rot'], p['root'])), ('L', mirror_pose(rig.src['meta']['nodes'], p['rot'], p['root']))):
        m = make_mask(rig, side)
        d, X, T = bake(rig, rot, root, m)          # the left shape is baked on the mirrored pose (the mesh weights are not exactly symmetric)
        out['d' + side] = d.astype(np.float32); out['mask' + side] = m.astype(np.float32)
        mv = np.linalg.norm(T - X, axis=1)
        print('%s: mask %d vertices > 0.01, %d > 0.5 | posed correction max %.1f mm, mean over mask %.1f mm | bind offset max %.1f mm' % (
            side, (m > 0.01).sum(), (m > 0.5).sum(), mv.max() * 1000, mv[m > 0.01].mean() * 1000, np.linalg.norm(d, axis=1).max() * 1000))
    np.savez(sys.argv[3], **out)


# ---- localized variant: smoothing happens only inside a region whose border is pinned to the skinned pose, so the corrected surface
#      meets plain skinning exactly at the border (no step), and a ring-distance ramp softens the join further
def ring_distance(nb, seeds):
    INF = 10 ** 9; d = np.full(len(nb), INF); q = list(np.where(seeds)[0]); d[seeds] = 0
    while q:
        nq = []
        for i in q:
            for j in nb[i]:
                if d[j] == INF: d[j] = d[i] + 1; nq.append(j)
        q = nq
    return d


def region_of(rig, side='R', y_lo=0.70, x_mid=0.015, front_nz=0.5):
    """the working hip's buttock and side: right of the cleft, above the upper thigh, not facing the front"""
    P, tris = rig.P, rig.tris
    sg = -1 if side == 'R' else 1
    fn = np.cross(P[tris[:, 1]] - P[tris[:, 0]], P[tris[:, 2]] - P[tris[:, 0]])
    vn = np.zeros_like(P)
    for k in range(3): np.add.at(vn, tris[:, k], fn)
    vn /= np.linalg.norm(vn, axis=1, keepdims=True) + 1e-15
    return (sg * P[:, 0] > x_mid) & (P[:, 1] > y_lo) & (vn[:, 2] < front_nz)


def bake_local(rig, pose_rot, pose_root, region, iters=200, lam=MUSH_LAMBDA, ramp=3):
    P, tris = rig.P, rig.tris
    nb, _ = neighbours(len(P), tris)
    A = lap_matrix(nb, len(P))
    pin = ~region | boundary(len(P), tris)
    S0 = smooth(P, A, pin, iters, lam); F0 = frames(S0, tris, nb)
    dlt = np.einsum('vji,vj->vi', F0, P - S0)
    M = rig.vertex_mats(pose_rot, pose_root)
    X = np.einsum('vij,vj->vi', M[:, :, :3], P) + M[:, :, 3]
    S1 = smooth(X, A, pin, iters, lam); F1 = frames(S1, tris, nb)
    Q = S1 + np.einsum('vij,vj->vi', F1, dlt)
    r = ring_distance(nb, pin)
    u = np.clip(r / ramp, 0, 1); m = u * u * (3 - 2 * u)
    T = X + m[:, None] * (Q - X)
    d = np.linalg.solve(M[:, :, :3], (T - X)[:, :, None])[:, :, 0]
    return d, X, T, m
