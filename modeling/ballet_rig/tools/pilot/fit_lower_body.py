"""Fit the MPFB 2 dancer body's lower half (waist -> toes) onto the ballet reference skeleton and re-weight it to the 26 joints.
Segment transforms (pelvis, thigh, shin, foot) are blended with the MPFB game-engine weights, so the fit is smooth;
the same weights, renamed, become the skin weights.  Writes lower_body.npz.
usage: python3 -I fit_lower_body.py ballet_poses.json lower_body.npz"""
import json, sys
import numpy as np
sys.path.insert(0, '/tmp/claude-0/-home-claude/f5f5a00f-4cae-5447-acd5-192de1b09e95/scratchpad/body')
from mh_body import build, game_engine_weights

src = json.load(open(sys.argv[1]))
names, parents = src['meta']['nodes'], src['meta']['parents']
idx = {n: i for i, n in enumerate(names)}
bl = np.array(src['meta']['bind_translation'])
BW = np.zeros((len(names), 3))
for i, n in enumerate(names):
    BW[i] = bl[i] + (BW[idx[parents[i]]] if parents[i] else 0)
T = lambda n: BW[idx[n]].copy()          # our bind-pose joint positions (metres)

V0, groups, J = build(muscle=0.6, weight=0.35, ideal=0.6)
W = game_engine_weights()

# ---- which vertices: body faces whose weight lies entirely on lower-body bones
LOWER = {'pelvis': 'Pelvis', 'spine_01': 'Lumbar_L0', 'spine_02': 'Thorax_T12', 'spine_03': 'Thorax_T12',
         'thigh_l': 'Hip_L', 'calf_l': 'Knee_L', 'foot_l': 'Ankle_L', 'ball_l': 'BallJoint_L',
         'thigh_r': 'Hip_R', 'calf_r': 'Knee_R', 'foot_r': 'Ankle_R', 'ball_r': 'BallJoint_R'}
nV = len(V0)
wmat = {b: np.zeros(nV) for b in W}
for b, d in W.items():
    for i, x in d.items(): wmat[b][i] = x
tot = sum(wmat.values()); low = sum(wmat[b] for b in LOWER)
body_faces = np.array(groups['body'])

# ---- global placement: uniform scale so hip->ankle matches 810 mm, hips centred on our pelvis
hipL, hipR = J['l-upper-leg'], J['r-upper-leg']
legMH = 0.5 * sum(np.linalg.norm(J[f'{s}-knee'] - J[f'{s}-upper-leg']) + np.linalg.norm(J[f'{s}-ankle'] - J[f'{s}-knee']) for s in 'lr')
s0 = (0.41 + 0.40) / legMH
cM = 0.5 * (hipL + hipR); cO = T('Pelvis')
G = lambda p: s0 * (np.asarray(p) - cM) + cO
VG = G(V0); JG = {k: G(v) for k, v in J.items()}

def rot_between(a, b):
    a = a / np.linalg.norm(a); b = b / np.linalg.norm(b); v = np.cross(a, b); c = float(np.dot(a, b))
    if np.linalg.norm(v) < 1e-12: return np.eye(3)
    vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + vx + vx @ vx * (1 / (1 + c))

def seg_xform(h, t, h2, t2):
    """rotate h->t onto h2->t2 (minimal rotation) and stretch only along the bone, keep girth"""
    u = (t - h) / np.linalg.norm(t - h); R = rot_between(t - h, t2 - h2); k = np.linalg.norm(t2 - h2) / np.linalg.norm(t - h)
    S = np.eye(3) + (k - 1) * np.outer(u, u)
    M = R @ S
    return lambda P: (np.asarray(P) - h) @ M.T + h2

KX = 0.94     # narrow the pelvis a little (hip joints: 96.6 -> 90.8 mm after scaling); the thigh transform does the rest
pel = lambda P: (np.asarray(P) - cO) * np.array([KX, 1, 1]) + cO
X = {'pelvis': pel, 'spine_01': pel, 'spine_02': pel, 'spine_03': pel}
land = {}
for s, S, sg in (('l', 'L', 1), ('r', 'R', -1)):
    H, K, A, F1 = JG[f'{s}-upper-leg'], JG[f'{s}-knee'], JG[f'{s}-ankle'], JG[f'{s}-foot-1']
    X[f'thigh_{s}'] = seg_xform(H, K, T(f'Hip_{S}'), T(f'Knee_{S}'))
    X[f'calf_{s}'] = seg_xform(K, A, T(f'Knee_{S}'), T(f'Ankle_{S}'))
    # foot + toes: yaw the foot straight, then a 2-D thin-plate spline in the sagittal plane through landmarks that are exact:
    # ankle centre, heel contact, ball contact, toe-tip contact (our solver's points), plus shape-keeping points (heel back, ball top)
    footv = np.where((wmat[f'foot_{s}'] + wmat[f'ball_{s}']) > 0.5)[0]
    footv = footv[np.isin(footv, body_faces.ravel())]
    P = VG[footv]
    toe_front = P[np.argmax(P[:, 2])]
    fwd = toe_front - A; yaw = np.arctan2(fwd[0], fwd[2])
    cy, sy = np.cos(-yaw), np.sin(-yaw)
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    L = (P - A) @ Ry.T                                    # foot vertices in an ankle frame, toes along +z
    sole = L[:, 1].min()
    f1 = (F1 - A) @ Ry.T
    heel_pts = L[L[:, 2] < 0]
    flat = heel_pts[heel_pts[:, 1] < sole + 0.0015]
    heel_b = flat[np.argmin(flat[:, 2])]                                            # rear end of the heel's floor contact
    heel_back = heel_pts[np.argmin(heel_pts[:, 2] + 5 * np.abs(heel_pts[:, 1] - (sole + 0.020)))]   # back of the heel ~2 cm up
    near = L[np.abs(L[:, 2] - f1[2]) < 0.006]
    ball_b = near[np.argmin(near[:, 1])]; ball_top = near[np.argmax(near[:, 1])]  # sole and top of the forefoot at the MTP line
    toe_b = L[np.argmax(L[:, 2] - 3 * (L[:, 1] - sole))]                            # front-bottom of the toes
    toe_f = L[np.argmax(L[:, 2])]                                                     # front of the toes
    off = lambda n: T(n) - T(f'Ankle_{S}')
    tgt_heel, tgt_ball, tgt_tip = off(f'Heel_{S}'), off(f'BallJoint_{S}') + np.array([0, -0.020, 0]), off(f'ToeTip_{S}')
    # outline kept tight around the contact points: heel back 10 mm behind the heel contact, toe front 2 mm past the tip contact
    # (a longer toe front reaches below the floor once the foot points steeply: 6 mm overhang = 2-4 mm below in tendu)
    srcp = np.array([[0, 0], heel_b[1:], ball_b[1:], toe_b[1:], heel_back[1:], ball_top[1:], toe_f[1:]])
    dstp = np.array([[0, 0], tgt_heel[1:], tgt_ball[1:], tgt_tip[1:],
                     [tgt_heel[1] + (heel_back - heel_b)[1], tgt_heel[2] - 0.010], tgt_ball[1:] + (ball_top - ball_b)[1:],
                     [tgt_tip[1] + (toe_f - toe_b)[1], tgt_tip[2] + 0.002]])
    def tps(src, dst):
        n = len(src); U = lambda r: np.where(r > 0, r * r * np.log(r + 1e-300), 0.0)
        Kd = U(np.linalg.norm(src[:, None] - src[None], axis=2)); Pm = np.c_[np.ones(n), src]
        Mtx = np.zeros((n + 3, n + 3)); Mtx[:n, :n] = Kd; Mtx[:n, n:] = Pm; Mtx[n:, :n] = Pm.T
        sol = np.linalg.solve(Mtx, np.r_[dst, np.zeros((3, 2))])
        return lambda Q: U(np.linalg.norm(Q[:, None] - src[None], axis=2)) @ sol[:n] + np.c_[np.ones(len(Q)), Q] @ sol[n:]
    warp = tps(srcp, dstp)
    A2 = T(f'Ankle_{S}')
    def foot_x(Pw, A=A, Ry=Ry, warp=warp, A2=A2):
        Lw = (np.asarray(Pw) - A) @ Ry.T
        return np.c_[Lw[:, 0], warp(Lw[:, 1:])] + A2
    X[f'foot_{s}'] = foot_x; X[f'ball_{s}'] = foot_x
    land[S] = dict(yaw_deg=round(float(np.degrees(yaw)), 2),
                   src_mm={k: (v * 1000).round(1).tolist() for k, v in dict(heel_bottom=heel_b, ball_bottom=ball_b, toe_bottom=toe_b, heel_back=heel_back, ball_top=ball_top).items()})

# ---- blend the segment transforms with the MPFB weights (only lower-body vertices are kept anyway)
keep_v = np.where((tot > 0) & (low / np.maximum(tot, 1e-9) > 0.999))[0]
Vf = np.zeros_like(VG)
wsum = np.zeros(nV)
for b, f in X.items():
    w = wmat[b]; m = w > 0
    if m.any(): Vf[m] += w[m, None] * f(VG[m]); wsum[m] += w[m]
ok = wsum > 0
Vf[ok] /= wsum[ok, None]

# ---- toe-length curve: MakeHuman's toes end almost square; real toes get shorter towards the little toe (the 2nd/3rd toe
#      carries the solver's tip contact). Shorten the lateral toes progressively, only past the ball line, so the toe tips
#      follow a natural arc and the little toes do not dip below the floor when a turned-out foot points forward.
TOE_SHORT, TOE_W = 0.024, 0.040        # up to 24 mm shorter at 45 mm lateral of the foot's centre line
for S, sg in (('L', 1), ('R', -1)):
    A2 = T(f'Ankle_{S}')
    fm_ = (wmat[f'foot_{"l" if S == "L" else "r"}'] + wmat[f'ball_{"l" if S == "L" else "r"}']) > 0.5
    rel = Vf - A2
    x_med = rel[:, 0] * (-sg)                          # + = towards the big toe
    lat = np.clip((-x_med - 0.005) / TOE_W, 0, 1) ** 1.2
    prog = np.clip((rel[:, 2] - 0.150) / 0.045, 0, 1)
    dz = TOE_SHORT * lat * prog
    Vf[fm_, 2] -= dz[fm_]

# ---- faces: lower body only, cut at the waist (below L0)
cut = T('Lumbar_L0')[1] - 0.012
keepset = np.zeros(nV, bool); keepset[keep_v] = True
fm = keepset[body_faces].all(1) & (Vf[body_faces][:, :, 1].max(1) < cut)
faces = body_faces[fm]
used = np.unique(faces); remap = -np.ones(nV, int); remap[used] = np.arange(len(used))
F = remap[faces]; P = Vf[used]

# ---- skin weights on our joints (top 4, normalised)
jw = np.zeros((len(used), len(names)))
for b, n in LOWER.items():
    jw[:, idx[n]] += wmat[b][used]
# MPFB's weights carry stray traces (0.0004-0.005) of the other leg's bones on some toe and knee vertices; harmless in the
# bind pose, they tear small triangles once the legs are apart. Away from the crotch (|x| > 30 mm) a vertex keeps one side only.
jside = np.array([1 if n.endswith('_L') else -1 if n.endswith('_R') else 0 for n in names])
vside = np.where(P[:, 0] > 0.03, 1, np.where(P[:, 0] < -0.03, -1, 0))
strip = (vside[:, None] != 0) & (jside[None, :] == -vside[:, None])
n_strip = int(((jw > 0) & strip).any(1).sum())
jw2 = np.where(strip, 0.0, jw); okw = jw2.sum(1) > 0; jw[okw] = jw2[okw]
print('stray other-leg weights removed on', n_strip, 'vertices')
order = np.argsort(-jw, axis=1)[:, :4]
J4 = order.astype(np.uint8); W4 = np.take_along_axis(jw, order, 1); W4 /= W4.sum(1, keepdims=True)

# ---- report: the fitted feet against the solver's contact points (bind pose)
rep = {'scale': round(float(s0), 4), 'vertices': int(len(P)), 'quads': int(len(F)), 'landmarks': land}
for S in 'LR':
    m = np.isin(J4[:, 0], [idx[f'Ankle_{S}'], idx[f'BallJoint_{S}']]); Pf = P[m]; A2 = T(f'Ankle_{S}')
    rel = Pf - A2
    heelz = rel[rel[:, 2] < 0]; ballz = rel[np.abs(rel[:, 2] - 0.140) < 0.010]; tipz = rel[rel[:, 2] > 0.170]
    rep[f'foot_{S}'] = dict(sole_min_y_mm=round(float(Pf[:, 1].min() * 1000), 2), heel_min_y_mm=round(float(heelz[:, 1].min() * 1000 + 75), 2),
                           ball_min_y_mm=round(float(ballz[:, 1].min() * 1000 + 75), 2), heel_back_z_mm=round(float(rel[:, 2].min() * 1000), 1),
                           toe_front_z_mm=round(float(rel[:, 2].max() * 1000), 1), width_mm=round(float((Pf[:, 0].max() - Pf[:, 0].min()) * 1000), 1))
print(json.dumps(rep, ensure_ascii=False, indent=1))
np.savez(sys.argv[2], P=P.astype(np.float32), F=F.astype(np.int32), J4=J4, W4=W4.astype(np.float32), joint_names=np.array(names))
print('saved', sys.argv[2], P.shape, F.shape)
