"""Derived helper joints for skinning (no solver change): their rotations are computed from the 26 reference joints.
  HipMid_s     at the hip, child of Pelvis : half the hip swing, a quarter of the thigh twist   (groin / buttock)
  ThighTwist_s at the hip, child of Pelvis : the full hip swing, half of the thigh twist         (upper/mid thigh)
  KneeMid_s    at the knee, child of Hip_s : half the knee rotation                             (knee)
  AnkleMid_s   at the ankle, child of Knee_s: half the ankle rotation                           (ankle front / heel)
The thigh twist is the twist about the bind thigh axis (0,-1,0) in a swing-twist split of the hip's local rotation."""
import numpy as np

def qmul(a, b):
    ax, ay, az, aw = a; bx, by, bz, bw = b
    return np.array([aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
                     aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz])
def qinv(q): return np.array([-q[0], -q[1], -q[2], q[3]])
def qpow(q, t):
    """q^t (slerp from identity), shortest arc"""
    q = q / np.linalg.norm(q)
    if q[3] < 0: q = -q
    w = min(1.0, q[3]); ang = 2 * np.arccos(w); s = np.sqrt(max(0.0, 1 - w * w))
    if s < 1e-9: return np.array([0, 0, 0, 1.0])
    ax = q[:3] / s; h = 0.5 * ang * t
    return np.r_[ax * np.sin(h), np.cos(h)]
def swing_twist(q, axis):
    q = q / np.linalg.norm(q); p = np.dot(q[:3], axis) * axis
    tw = np.r_[p, q[3]]; n = np.linalg.norm(tw)
    tw = np.array([0, 0, 0, 1.0]) if n < 1e-9 else tw / n
    return qmul(q, qinv(tw)), tw

HELPERS = []   # (name, parent, bind translation)
for s, sg in (('L', 1), ('R', -1)):
    HELPERS += [(f'HipMid_{s}', 'Pelvis', [sg * 0.085, 0, 0]), (f'ThighTwist_{s}', 'Pelvis', [sg * 0.085, 0, 0]),
                (f'KneeMid_{s}', f'Hip_{s}', [0, -0.41, 0]), (f'AnkleMid_{s}', f'Knee_{s}', [0, -0.40, 0])]

def helper_rots(rot, idx):
    """rot: list of local quaternions [x,y,z,w] for the 26 joints (one frame) -> dict of helper local quaternions"""
    out = {}
    for s in 'LR':
        sw, tw = swing_twist(np.array(rot[idx[f'Hip_{s}']]), np.array([0, -1.0, 0]))
        out[f'HipMid_{s}'] = qmul(qpow(sw, 0.5), qpow(tw, 0.25))
        out[f'ThighTwist_{s}'] = qmul(sw, qpow(tw, 0.5))
        out[f'KneeMid_{s}'] = qpow(np.array(rot[idx[f'Knee_{s}']]), 0.5)
        out[f'AnkleMid_{s}'] = qpow(np.array(rot[idx[f'Ankle_{s}']]), 0.5)
    return out

def redistribute(P, J4, W4, names, bind_world, all_names):
    """move skin weight onto the helper joints. P: bind positions; J4/W4: top-4 weights over the 26 joints.
    returns dense weights over all_names (26 + helpers)"""
    idx = {n: i for i, n in enumerate(all_names)}
    Wd = np.zeros((len(P), len(all_names)))
    for k in range(4): np.add.at(Wd, (np.arange(len(P)), J4[:, k]), W4[:, k])
    for s in 'LR':
        pel = Wd[:, idx['Pelvis']] + Wd[:, idx['Lumbar_L0']] + Wd[:, idx['Thorax_T12']]
        H, K, A = Wd[:, idx[f'Hip_{s}']].copy(), Wd[:, idx[f'Knee_{s}']].copy(), Wd[:, idx[f'Ankle_{s}']].copy()
        hip_p, knee_p, ank_p = bind_world[idx[f'Hip_{s}']], bind_world[idx[f'Knee_{s}']], bind_world[idx[f'Ankle_{s}']]
        # 1) pelvis <-> thigh: the pelvis weights stay as they are (both legs meet at the crotch); only this leg's thigh
        #    share is softened: where the pelvis also pulls, part of it goes to HipMid (half swing, quarter twist)
        side_mask = (H > 0)
        q = np.where(side_mask, pel / np.maximum(pel + H, 1e-12), 0)          # 0 = pure thigh, ->1 = mostly pelvis
        Wd[side_mask, idx[f'HipMid_{s}']] += (H * q)[side_mask]
        thigh_w = H * (1 - q)
        # 2) along the thigh: half twist near the hip -> full twist towards the knee
        t = np.clip(np.dot(P - hip_p, (knee_p - hip_p)) / np.dot(knee_p - hip_p, knee_p - hip_p), 0, 1)
        r = np.clip((t - 0.10) / 0.70, 0, 1); r = r * r * (3 - 2 * r)
        Wd[side_mask, idx[f'Hip_{s}']] = 0
        Wd[side_mask, idx[f'ThighTwist_{s}']] += (thigh_w * (1 - r))[side_mask]
        Wd[side_mask, idx[f'Hip_{s}']] += (thigh_w * r)[side_mask]
        # 3) thigh <-> shin around the knee: g = shin share; 0..0.5 -> Hip..KneeMid, 0.5..1 -> KneeMid..Knee
        Hn = Wd[:, idx[f'Hip_{s}']] + Wd[:, idx[f'ThighTwist_{s}']]
        m = (Hn > 0) & (K > 0); tot = Hn + K; g = np.where(tot > 0, K / np.maximum(tot, 1e-12), 0)
        a = np.clip(2 * g, 0, 1); b = np.clip(2 * g - 1, 0, 1)
        scaleH = np.where(Hn > 0, tot * (1 - a) / np.maximum(Hn, 1e-12), 0)
        Wd[m, idx[f'Hip_{s}']] *= scaleH[m]; Wd[m, idx[f'ThighTwist_{s}']] *= scaleH[m]
        Wd[m, idx[f'KneeMid_{s}']] += (tot * (a - b))[m]; Wd[m, idx[f'Knee_{s}']] = (tot * b)[m]
        # 4) shin <-> foot around the ankle: h = foot share; 0..0.5 -> Knee..AnkleMid, 0.5..1 -> AnkleMid..Ankle
        Kn = Wd[:, idx[f'Knee_{s}']]
        m = (Kn > 0) & (A > 0); tot = Kn + A; h = np.where(tot > 0, A / np.maximum(tot, 1e-12), 0)
        a = np.clip(2 * h, 0, 1); b = np.clip(2 * h - 1, 0, 1)
        Wd[m, idx[f'Knee_{s}']] = (tot * (1 - a))[m]; Wd[m, idx[f'AnkleMid_{s}']] += (tot * (a - b))[m]; Wd[m, idx[f'Ankle_{s}']] = (tot * b)[m]
    Wd = np.maximum(Wd, 0); Wd /= Wd.sum(1, keepdims=True)
    return Wd
