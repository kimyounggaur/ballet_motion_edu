"""Pose the pilot body in Python exactly as the GLB does (34 joints = 26 reference + 8 helpers, linear blend skinning),
so corrective shapes can be baked and measured without a browser.
  rig = Rig('ballet_poses.json', 'lower_body_v3.npz')
  X = rig.pose(rot26, root)        -> posed vertex positions (n, 3)
  M = rig.vertex_mats(rot26, root) -> blended skinning matrices per vertex (n, 3, 4)"""
import json
import numpy as np
from helpers import HELPERS, helper_rots, redistribute


def qmat(q):
    x, y, z, w = q / np.linalg.norm(q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


class Rig:
    def __init__(self, poses_json, mesh_npz):
        self.src = json.load(open(poses_json))
        meta = self.src['meta']
        base, par = list(meta['nodes']), list(meta['parents'])
        bl = np.array(meta['bind_translation'], float)
        idx = {n: i for i, n in enumerate(base)}
        bw = np.zeros((len(base), 3))
        for i, n in enumerate(base):
            bw[i] = bl[i] + (bw[idx[par[i]]] if par[i] else 0)
        self.base = base
        names, parents = list(base), list(par)
        for hn, hp, ht in HELPERS:
            names.append(hn); parents.append(hp); bl = np.vstack([bl, ht]); bw = np.vstack([bw, bw[idx[hp]] + np.array(ht)])
            idx[hn] = len(names) - 1
        self.names, self.parents, self.idx, self.bind_local, self.bind_world = names, parents, idx, bl, bw
        children = {n: [c for c in names if parents[idx[c]] == n] for n in names}
        self.animated = set(n for n in base if children[n]) | set(h[0] for h in HELPERS)   # leaves keep identity, as in the GLB
        self.order = []                                                                   # parents before children
        todo = [n for n in names if not parents[idx[n]]]
        while todo:
            n = todo.pop(0); self.order.append(n); todo += children[n]
        m = np.load(mesh_npz)
        self.P = m['P'].astype(np.float64); self.Q = m['F']
        Wd = redistribute(self.P, m['J4'], m['W4'], base, bw, names)
        o = np.argsort(-Wd, axis=1)[:, :4]
        W4 = np.take_along_axis(Wd, o, 1).astype(np.float32); W4 /= W4.sum(1, keepdims=True)
        J4 = o.copy(); J4[W4 <= 0] = 0
        self.J4, self.W4 = J4, W4.astype(np.float64)
        self.tris = np.r_[self.Q[:, [0, 1, 2]], self.Q[:, [0, 2, 3]]]

    def joint_world(self, rot26, root):
        bidx = {n: i for i, n in enumerate(self.base)}
        hr = helper_rots(rot26, bidx)
        R, T = {}, {}
        for n in self.order:
            i = self.idx[n]
            q = np.array(rot26[bidx[n]]) if n in bidx else hr[n]
            Rl = qmat(q) if n in self.animated else np.eye(3)
            p = self.parents[i]
            if not p:
                R[n], T[n] = Rl, np.array(root, float)
            else:
                R[n] = R[p] @ Rl; T[n] = T[p] + R[p] @ self.bind_local[i]
        return R, T

    def skin_mats(self, rot26, root):
        """per joint: posed = A[j] @ bind + b[j]  (world transform times the inverse bind matrix)"""
        R, T = self.joint_world(rot26, root)
        A = np.stack([R[n] for n in self.names]); b = np.stack([T[n] - R[n] @ self.bind_world[self.idx[n]] for n in self.names])
        return A, b

    def vertex_mats(self, rot26, root):
        A, b = self.skin_mats(rot26, root)
        L = np.einsum('vk,vkij->vij', self.W4, A[self.J4]); t = np.einsum('vk,vki->vi', self.W4, b[self.J4])
        return np.concatenate([L, t[:, :, None]], axis=2)

    def pose(self, rot26, root, P=None):
        M = self.vertex_mats(rot26, root); P = self.P if P is None else P
        return np.einsum('vij,vj->vi', M[:, :, :3], P) + M[:, :, 3]


def edges_of(tris):
    e = np.sort(np.r_[tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]], axis=1)
    return np.unique(e, axis=0)


def face_normals(X, tris):
    n = np.cross(X[tris[:, 1]] - X[tris[:, 0]], X[tris[:, 2]] - X[tris[:, 0]])
    return n / (np.linalg.norm(n, axis=1, keepdims=True) + 1e-15)


def edge_faces(tris):
    """for each interior edge: the two triangles that share it"""
    d = {}
    for t, (a, b, c) in enumerate(tris):
        for u, v in ((a, b), (b, c), (c, a)):
            d.setdefault((min(u, v), max(u, v)), []).append(t)
    pairs = [(k, v) for k, v in d.items() if len(v) == 2]
    return np.array([k for k, v in pairs]), np.array([v for k, v in pairs])


def dihedral(X, tris, ef):
    """bend angle (deg) across each interior edge: 0 = flat"""
    n = face_normals(X, tris)
    return np.degrees(np.arccos(np.clip(np.einsum('ij,ij->i', n[ef[:, 0]], n[ef[:, 1]]), -1, 1)))
