"""Pilot GLB: MPFB 2 (CC0) lower body fitted to the ballet reference skeleton (tights + slipper materials), the stick figure
for the upper body, and the same 7 animations as ballet_rig_poses.glb.
usage: python3 -I build_body_glb.py ballet_poses.json lower_body.npz OUT.glb [helpers] [correctives.npz]
correctives.npz (from corrective.py): two morph targets on the body, Corr_Arabesque_R / _L, whose weights are keyed in every animation
from the hips' backward lift: w = smoothstep(30 deg, 70 deg, atan2(-u.z, -u.y)), u = hip local rotation applied to (0, -1, 0)."""
import json, struct, sys
import numpy as np
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from helpers import HELPERS, helper_rots, redistribute
USE_HELPERS = len(sys.argv) > 4 and sys.argv[4] == "helpers"
CORR = np.load(sys.argv[5]) if len(sys.argv) > 5 else None
CORR_E0, CORR_E1 = 30.0, 70.0          # deg of backward hip lift (relative to the pelvis) where the arabesque corrective starts / is full

src = json.load(open(sys.argv[1])); mesh = np.load(sys.argv[2])
meta = src['meta']; names, parents = meta['nodes'], meta['parents']
idx = {n: i for i, n in enumerate(names)}
N = len(names)
bind_local = np.array(meta['bind_translation'], dtype=np.float64)
bind_world = np.zeros((N, 3))
for i, n in enumerate(names):
    bind_world[i] = bind_local[i] + (bind_world[idx[parents[i]]] if parents[i] else 0)
children = {n: [c for c in names if parents[idx[c]] == n] for n in names}
base_names = list(names)
if USE_HELPERS:
    for hn, hp, ht in HELPERS:
        names = names + [hn]; parents = parents + [hp]
        bind_local = np.vstack([bind_local, ht]); bind_world = np.vstack([bind_world, bind_world[idx[hp]] + np.array(ht)])
        idx[hn] = len(names) - 1
    N = len(names)
    children = {n: [c for c in names if parents[idx[c]] == n] for n in names}
leaves = [n for n in base_names if not children[n]]
animated = [n for n in base_names if n not in leaves] + ([h[0] for h in HELPERS] if USE_HELPERS else [])

buf = bytearray(); views = []; accessors = []
def add_view(data, target=None):
    global buf
    while len(buf) % 4: buf += b'\0'
    off = len(buf); buf += data
    v = {'buffer': 0, 'byteOffset': off, 'byteLength': len(data)}
    if target: v['target'] = target
    views.append(v); return len(views) - 1
def add_acc(arr, ctype, typ, target=None, minmax=False):
    arr = np.ascontiguousarray(arr); view = add_view(arr.tobytes(), target); count = arr.shape[0]
    a = {'bufferView': view, 'componentType': ctype, 'count': int(count), 'type': typ}
    if minmax:
        flat = arr.reshape(count, -1); a['min'] = [float(x) for x in flat.min(0)]; a['max'] = [float(x) for x in flat.max(0)]
    accessors.append(a); return len(accessors) - 1
F32, U8, U16, U32 = 5126, 5121, 5123, 5125

def srgb_to_linear(h):
    c = np.array([int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)])
    return [float(x) for x in np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)] + [1.0]
TIGHTS, SLIP = srgb_to_linear('#ecbab6'), srgb_to_linear('#de9a94')
materials = [
    {'name': 'tights + slippers (vertex colour)', 'pbrMetallicRoughness': {'baseColorFactor': [1, 1, 1, 1], 'metallicFactor': 0.0, 'roughnessFactor': 0.72}},
    {'name': 'stick (upper body placeholder)', 'pbrMetallicRoughness': {'baseColorFactor': [0.54, 0.54, 0.52, 1], 'metallicFactor': 0.0, 'roughnessFactor': 0.7}},
]
prims = []

# ---- body: smooth normals over the whole lower body, split into tights / slippers by the dominant joint
P = mesh['P'].astype(np.float64); Q = mesh['F']; J4 = mesh['J4']; W4 = mesh['W4']
if USE_HELPERS:
    Wd = redistribute(P, J4, W4, base_names, bind_world, names)
    order = np.argsort(-Wd, axis=1)[:, :4]
    J4 = order.astype(np.uint8); W4 = np.take_along_axis(Wd, order, 1).astype(np.float32); W4 /= W4.sum(1, keepdims=True)
J4 = J4.copy(); J4[W4 <= 0] = 0                    # unused influence slots point at joint 0 (glTF validator rule)
tris = np.r_[Q[:, [0, 1, 2]], Q[:, [0, 2, 3]]]
fn = np.cross(P[tris[:, 1]] - P[tris[:, 0]], P[tris[:, 2]] - P[tris[:, 0]])
# outward check on the largest connected thing: normals should point away from the leg axes on average
nrm = np.zeros_like(P)
for k in range(3): np.add.at(nrm, tris[:, k], fn)
nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-12
cen = P.mean(0)
legness = np.einsum('ij,ij->i', nrm, P - np.array([0, P[:, 1].mean(), 0]) * np.array([0, 1, 0]) - np.c_[np.zeros(len(P)), np.zeros(len(P)), np.zeros(len(P))])
# slipper line: a plane through the ankle region, higher at the heel than over the instep (bind pose, per foot)
col = np.zeros((len(P), 4), np.float32)
for S in 'LR':
    A = bind_world[idx[f'Ankle_{S}']]
    m = np.isin(J4[:, 0], [idx[f'Knee_{S}'], idx[f'Ankle_{S}'], idx[f'BallJoint_{S}']])
    z = P[:, 2] - A[2]; thr = np.clip(0.050 - 0.12 * z, 0.030, 0.060)
    t = np.clip((thr - P[:, 1]) / 0.006 + 0.5, 0, 1); t = t * t * (3 - 2 * t)
    t = np.where(m, t, 0.0)
    col += (t[:, None] * np.array(SLIP)[None]).astype(np.float32) * m[:, None]
base = np.array(TIGHTS, np.float32)
w_slip = np.zeros(len(P))
for S in 'LR':
    A = bind_world[idx[f'Ankle_{S}']]
    m = np.isin(J4[:, 0], [idx[f'Knee_{S}'], idx[f'Ankle_{S}'], idx[f'BallJoint_{S}']])
    z = P[:, 2] - A[2]; thr = np.clip(0.050 - 0.12 * z, 0.030, 0.060)
    t = np.clip((thr - P[:, 1]) / 0.006 + 0.5, 0, 1); t = t * t * (3 - 2 * t)
    w_slip = np.maximum(w_slip, np.where(m & (np.abs(P[:, 0] - A[0]) < 0.08), t, 0.0))
COL = (base[None] * (1 - w_slip[:, None]) + np.array(SLIP, np.float32)[None] * w_slip[:, None]).astype(np.float32); COL[:, 3] = 1
prims.append({'attributes': {'POSITION': add_acc(P.astype(np.float32), F32, 'VEC3', 34962, minmax=True),
                             'NORMAL': add_acc(nrm.astype(np.float32), F32, 'VEC3', 34962),
                             'COLOR_0': add_acc(COL, F32, 'VEC4', 34962),
                             'JOINTS_0': add_acc(J4.astype(np.uint8), U8, 'VEC4', 34962),
                             'WEIGHTS_0': add_acc(W4.astype(np.float32), F32, 'VEC4', 34962)},
              'indices': add_acc(tris.astype(np.uint32).reshape(-1), U32, 'SCALAR', 34963), 'material': 0, 'mode': 4})
tri_foot = np.zeros(len(tris), bool)
TARGETS = []
if CORR is not None:
    def vnormals(X):
        f = np.cross(X[tris[:, 1]] - X[tris[:, 0]], X[tris[:, 2]] - X[tris[:, 0]]); n = np.zeros_like(X)
        for k in range(3): np.add.at(n, tris[:, k], f)
        return n / (np.linalg.norm(n, axis=1, keepdims=True) + 1e-12)
    prims[0]['targets'] = []
    for side in 'RL':
        d = CORR['d' + side].astype(np.float64)
        dn = vnormals(P + d) - nrm; dn[np.linalg.norm(d, axis=1) < 1e-7] = 0          # untouched vertices keep their normal exactly
        prims[0]['targets'].append({'POSITION': add_acc(d.astype(np.float32), F32, 'VEC3', 34962, minmax=True), 'NORMAL': add_acc(dn.astype(np.float32), F32, 'VEC3', 34962)})
        TARGETS.append(f'Corr_Arabesque_{side}')
body_prims, prims = prims, []

# ---- stick figure for the upper body only (spine, head, arms)
stick = []
def perp(u):
    a = np.array([1.0, 0, 0]) if abs(u[0]) < 0.9 else np.array([0, 1.0, 0])
    v = np.cross(u, a); v /= np.linalg.norm(v); return v, np.cross(u, v)
def emit(tlist, j):
    c = np.mean([p for t in tlist for p in t], axis=0)
    for a, b, d in tlist:
        n = np.cross(b - a, d - a); stick.append(((a, b, d) if np.dot(n, (a + b + d) / 3 - c) > 0 else (a, d, b), j))
def bone(p0, p1, j, rmax=0.022):
    d = p1 - p0; L = np.linalg.norm(d); u = d / L; v, w = perp(u); r = min(rmax, 0.16 * L); c = p0 + 0.15 * d
    ring = [c + r * (np.cos(k * np.pi / 2) * v + np.sin(k * np.pi / 2) * w) for k in range(4)]
    emit([t for k in range(4) for t in ((p0, ring[(k + 1) % 4], ring[k]), (ring[k], ring[(k + 1) % 4], p1))], j)
def octa(c, r, j):
    Pq = [c + r * np.array(x, dtype=float) for x in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))]
    emit([(Pq[a], Pq[b], Pq[d]) for a, b, d in [(0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4), (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5)]], j)
UPPER = {'Lumbar_L0', 'Thorax_T12', 'Neck_C7', 'Head_HJ', 'HeadTop_target'} | {f'{n}_{s}' for n in ('Shoulder', 'Elbow', 'Wrist', 'HandTip') for s in 'LR'}
for n in names:
    for c in children[n]:
        if c in UPPER: bone(bind_world[idx[n]], bind_world[idx[c]], idx[n])
    if n in UPPER and n not in leaves and n != 'Head_HJ': octa(bind_world[idx[n]], 0.016, idx[n])
octa(bind_world[idx['Head_HJ']] + np.array([0, 0.09, 0.01]), 0.075, idx['Head_HJ'])
sp = np.array([p for t, j in stick for p in t], dtype=np.float32)
sn = np.repeat(np.array([np.cross(t[1] - t[0], t[2] - t[0]) / (np.linalg.norm(np.cross(t[1] - t[0], t[2] - t[0])) + 1e-12) for t, j in stick]), 3, axis=0).astype(np.float32)
sj = np.zeros((len(sp), 4), np.uint8); sj[:, 0] = np.repeat([j for t, j in stick], 3)
sw = np.zeros((len(sp), 4), np.float32); sw[:, 0] = 1
stick_prims = [{'attributes': {'POSITION': add_acc(sp, F32, 'VEC3', 34962, minmax=True), 'NORMAL': add_acc(sn, F32, 'VEC3', 34962),
                             'JOINTS_0': add_acc(sj, U8, 'VEC4', 34962), 'WEIGHTS_0': add_acc(sw, F32, 'VEC4', 34962)}, 'material': 1, 'mode': 4}]

ibm = np.zeros((N, 16), np.float32)
for i in range(N):
    m = np.eye(4); m[:3, 3] = -bind_world[i]; ibm[i] = m.T.reshape(-1)
ibm_acc = add_acc(ibm, F32, 'MAT4')

def continuous(q):
    q = q / np.linalg.norm(q, axis=1, keepdims=True)
    for k in range(1, len(q)):
        if np.dot(q[k], q[k - 1]) < 0: q[k] = -q[k]
    return q.astype(np.float32)
animations = []
BODY_NODE = N                                    # the body mesh node comes right after the joints
def corr_weight(q):
    """backward lift of the thigh relative to the pelvis (deg) -> corrective weight"""
    x, y, z, w = q / np.linalg.norm(q)
    uy, uz = -(1 - 2 * (x * x + z * z)), -(2 * (y * z + x * w))      # u = R(q) (0, -1, 0): y and z components
    e = np.degrees(np.arctan2(-uz, -uy)); t = np.clip((e - CORR_E0) / (CORR_E1 - CORR_E0), 0, 1)
    return float(t * t * (3 - 2 * t))
def add_anim(name, times, rots, roots, interp, extras=None):
    t_acc = add_acc(np.array(times, np.float32), F32, 'SCALAR', minmax=True); samplers, channels = [], []
    if USE_HELPERS:
        bidx = {n: i for i, n in enumerate(base_names)}
        rots = [list(r) + [list(helper_rots(r, bidx)[h[0]]) for h in HELPERS] for r in rots]
    rots = np.array(rots, np.float64)
    for n in animated:
        samplers.append({'input': t_acc, 'output': add_acc(continuous(rots[:, idx[n], :].copy()), F32, 'VEC4'), 'interpolation': interp})
        channels.append({'sampler': len(samplers) - 1, 'target': {'node': idx[n], 'path': 'rotation'}})
    samplers.append({'input': t_acc, 'output': add_acc(np.array(roots, np.float32), F32, 'VEC3'), 'interpolation': interp})
    channels.append({'sampler': len(samplers) - 1, 'target': {'node': idx['Pelvis'], 'path': 'translation'}})
    if TARGETS:
        W = np.array([[corr_weight(r[base_names.index(f'Hip_{s}')]) for s in 'RL'] for r in rots[:, :len(base_names)]], np.float32)
        samplers.append({'input': t_acc, 'output': add_acc(W.reshape(-1), F32, 'SCALAR'), 'interpolation': interp})
        channels.append({'sampler': len(samplers) - 1, 'target': {'node': BODY_NODE, 'path': 'weights'}})
    a = {'name': name, 'samplers': samplers, 'channels': channels}
    if extras: a['extras'] = extras
    animations.append(a)
poses = src['test_poses']
add_anim('TestPoses', list(range(len(poses))) + [len(poses)], [p['rot'] for p in poses] + [poses[-1]['rot']], [p['root'] for p in poses] + [poses[-1]['root']], 'STEP',
         extras={'poses': [{'second': i, 'name': p['name'], 'label': p['label']} for i, p in enumerate(poses)]})
for k, c in enumerate(src['clips']):
    fr = c['frames']
    add_anim(f'Move{k + 1}_{c["name"]}', [i / c['fps'] for i in range(len(fr))], [f['rot'] for f in fr], [f['root'] for f in fr], 'LINEAR')

nodes = []
for i, n in enumerate(names):
    nd = {'name': n, 'translation': [float(x) for x in bind_local[i]]}
    if children[n]: nd['children'] = [idx[c] for c in children[n]]
    nodes.append(nd)
nodes.append({'name': 'BalletLowerBodyPilot', 'mesh': 0, 'skin': 0})
nodes.append({'name': 'UpperBodyStick', 'mesh': 1, 'skin': 0})
gltf = {'asset': {'version': '2.0', 'generator': 'ballet3d lower-body pilot (MPFB 2 CC0 assets fitted to the ballet reference skeleton)',
                  'copyright': 'Body mesh derived from MakeHuman/MPFB 2 assets released under CC0 1.0',
                  'extras': {'units': 'metres', 'axes': '+X figure left, +Y up, +Z forward', 'mpfb_macro': {'gender': 'female', 'age': 'young', 'muscle': 0.6, 'weight': 0.35, 'ideal_proportions': 0.6}}},
        'scene': 0, 'scenes': [{'name': 'BalletLowerBodyPilot', 'nodes': [0, len(nodes) - 2, len(nodes) - 1]}], 'nodes': nodes,
        'meshes': [dict({'name': 'BalletLowerBodyPilot', 'primitives': body_prims},
                        **({'weights': [0.0] * len(TARGETS), 'extras': {'targetNames': TARGETS,
                            'corrective_driver': {'formula': 'w = smoothstep(e0, e1, e); e = degrees(atan2(-u.z, -u.y)); u = hip local rotation (relative to Pelvis) applied to (0, -1, 0)',
                                                  'e0_deg': CORR_E0, 'e1_deg': CORR_E1, 'Corr_Arabesque_R': 'Hip_R', 'Corr_Arabesque_L': 'Hip_L'}}} if TARGETS else {})),
                   {'name': 'UpperBodyStick', 'primitives': stick_prims}], 'materials': materials,
        'skins': [{'name': 'BalletRig', 'joints': list(range(N)), 'skeleton': 0, 'inverseBindMatrices': ibm_acc}],
        'animations': animations, 'accessors': accessors, 'bufferViews': views}
while len(buf) % 4: buf += b'\0'
gltf['buffers'] = [{'byteLength': len(buf)}]
js = json.dumps(gltf, separators=(',', ':'), ensure_ascii=False).encode('utf-8'); js += b' ' * (-len(js) % 4)
out = struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(buf)) + struct.pack('<II', len(js), 0x4E4F534A) + js + struct.pack('<II', len(buf), 0x004E4942) + bytes(buf)
open(sys.argv[3], 'wb').write(out)
print(sys.argv[3], len(out) // 1024, 'KB |', N, 'joints |', len(P), 'body vertices,', len(tris), 'body triangles |', len(stick), 'stick triangles | morph targets', TARGETS)
