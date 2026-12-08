"""Build ballet_rig_poses.glb: the 26-joint reference skeleton as a skin (so Blender imports it as an Armature), a small skinned
stick figure to look at, and animations: TestPoses (16 poses, one per second, STEP) + one clip per move (30 fps, LINEAR).
usage: python3 build_glb.py ballet_poses.json OUT.glb"""
import json, struct, sys
import numpy as np

src = json.load(open(sys.argv[1]))
meta = src['meta']
names, parents = meta['nodes'], meta['parents']
idx = {n: i for i, n in enumerate(names)}
bind_local = np.array(meta['bind_translation'], dtype=np.float64)
N = len(names)
bind_world = np.zeros((N, 3))
for i, n in enumerate(names):
    p = parents[i]
    bind_world[i] = bind_local[i] + (bind_world[idx[p]] if p else 0)
children = {n: [c for c in names if parents[idx[c]] == n] for n in names}
leaves = [n for n in names if not children[n]]
animated = [n for n in names if n not in leaves]

# ---------------- binary buffer helpers
buf = bytearray(); views = []; accessors = []
def add_view(data, target=None):
    global buf
    while len(buf) % 4: buf += b'\0'
    off = len(buf); buf += data
    v = {'buffer': 0, 'byteOffset': off, 'byteLength': len(data)}
    if target: v['target'] = target
    views.append(v); return len(views) - 1
def add_acc(arr, ctype, typ, target=None, minmax=False, normalized=False):
    arr = np.ascontiguousarray(arr)
    view = add_view(arr.tobytes(), target)
    count = arr.shape[0]
    a = {'bufferView': view, 'componentType': ctype, 'count': int(count), 'type': typ}
    if normalized: a['normalized'] = True
    if minmax:
        flat = arr.reshape(count, -1)
        a['min'] = [float(x) for x in flat.min(axis=0)]; a['max'] = [float(x) for x in flat.max(axis=0)]
    accessors.append(a); return len(accessors) - 1
F32, U8, U16 = 5126, 5121, 5123

# ---------------- stick figure geometry (bind pose, world space), every vertex 100 % on one joint
groups = {'C': [], 'L': [], 'R': []}   # per material: list of (triangles as 3 positions, joint index)
def side(n): return 'L' if n.endswith('_L') else 'R' if n.endswith('_R') else 'C'
def perp(u):
    a = np.array([1.0, 0, 0]) if abs(u[0]) < 0.9 else np.array([0, 1.0, 0])
    v = np.cross(u, a); v /= np.linalg.norm(v); w = np.cross(u, v); return v, w
def emit(tris, j, grp):
    """add triangles wound counter-clockwise seen from outside (normal pointing away from the shape's centre)"""
    cen = np.mean([p for t in tris for p in t], axis=0)
    for a, b, c in tris:
        n = np.cross(b - a, c - a)
        groups[grp].append(((a, b, c) if np.dot(n, (a + b + c) / 3 - cen) > 0 else (a, c, b), j))
def bone(p0, p1, j, grp, rmax=0.022):
    d = p1 - p0; L = np.linalg.norm(d); u = d / L; v, w = perp(u)
    r = min(rmax, 0.16 * L); c = p0 + 0.15 * d
    ring = [c + r * (np.cos(k * np.pi / 2) * v + np.sin(k * np.pi / 2) * w) for k in range(4)]
    tris = []
    for k in range(4):
        a, b = ring[k], ring[(k + 1) % 4]
        tris += [(p0, b, a), (a, b, p1)]
    emit(tris, j, grp)
def octa(c, r, j, grp):
    P = [c + r * np.array(x, dtype=float) for x in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))]
    faces = [(0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4), (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5)]
    emit([(P[f[0]], P[f[1]], P[f[2]]) for f in faces], j, grp)
for n in names:
    i = idx[n]
    for c in children[n]:
        bone(bind_world[i], bind_world[idx[c]], i, side(c) if side(c) != 'C' else side(n))
    if n not in leaves and n != 'Head_HJ': octa(bind_world[i], 0.016, i, side(n))
octa(bind_world[idx['Head_HJ']] + np.array([0, 0.09, 0.01]), 0.075, idx['Head_HJ'], 'C')   # head

mat_rgba = {'C': [0.54, 0.54, 0.52, 1], 'L': [0.16, 0.47, 0.84, 1], 'R': [0.92, 0.41, 0.20, 1]}
materials, prims = [], []
for gname in ('C', 'L', 'R'):
    tris = groups[gname]
    pos = np.array([p for t, j in tris for p in t], dtype=np.float32)
    nrm = []
    for t, j in tris:
        nv = np.cross(t[1] - t[0], t[2] - t[0]); nv = nv / (np.linalg.norm(nv) + 1e-12); nrm += [nv] * 3
    nrm = np.array(nrm, dtype=np.float32)
    jnt = np.zeros((len(pos), 4), dtype=np.uint8); jnt[:, 0] = np.repeat([j for t, j in tris], 3)
    wgt = np.zeros((len(pos), 4), dtype=np.float32); wgt[:, 0] = 1
    materials.append({'name': {'C': 'center', 'L': 'left (+X)', 'R': 'right (-X)'}[gname],
                      'pbrMetallicRoughness': {'baseColorFactor': mat_rgba[gname], 'metallicFactor': 0.0, 'roughnessFactor': 0.7}})
    prims.append({'attributes': {'POSITION': add_acc(pos, F32, 'VEC3', 34962, minmax=True), 'NORMAL': add_acc(nrm, F32, 'VEC3', 34962),
                                 'JOINTS_0': add_acc(jnt, U8, 'VEC4', 34962), 'WEIGHTS_0': add_acc(wgt, F32, 'VEC4', 34962)},
                  'material': len(materials) - 1, 'mode': 4})

# inverse bind matrices: bind rotations are identity, so each is a pure translation by -bind_world (column-major)
ibm = np.zeros((N, 16), dtype=np.float32)
for i in range(N):
    m = np.eye(4); m[:3, 3] = -bind_world[i]
    ibm[i] = m.T.reshape(-1)
ibm_acc = add_acc(ibm, F32, 'MAT4')

# ---------------- animations
def continuous(q):   # keep consecutive quaternions in the same hemisphere (componentwise interpolation in DCCs)
    q = q / np.linalg.norm(q, axis=1, keepdims=True)
    for k in range(1, len(q)):
        if np.dot(q[k], q[k - 1]) < 0: q[k] = -q[k]
    return q.astype(np.float32)
animations = []
def add_anim(name, times, rots, roots, interp, extras=None):
    t_acc = add_acc(np.array(times, dtype=np.float32), F32, 'SCALAR', minmax=True)
    samplers, channels = [], []
    rots = np.array(rots, dtype=np.float64)          # frames x N x 4
    for n in animated:
        q = continuous(rots[:, idx[n], :].copy())
        samplers.append({'input': t_acc, 'output': add_acc(q, F32, 'VEC4'), 'interpolation': interp})
        channels.append({'sampler': len(samplers) - 1, 'target': {'node': idx[n], 'path': 'rotation'}})
    samplers.append({'input': t_acc, 'output': add_acc(np.array(roots, dtype=np.float32), F32, 'VEC3'), 'interpolation': interp})
    channels.append({'sampler': len(samplers) - 1, 'target': {'node': idx['Pelvis'], 'path': 'translation'}})
    a = {'name': name, 'samplers': samplers, 'channels': channels}
    if extras: a['extras'] = extras
    animations.append(a)

poses = src['test_poses']
times = list(range(len(poses))) + [len(poses)]          # each pose holds for 1 s; a closing key gives the last one its second
rots = [p['rot'] for p in poses] + [poses[-1]['rot']]
roots = [p['root'] for p in poses] + [poses[-1]['root']]
add_anim('TestPoses', times, rots, roots, 'STEP',
         extras={'poses': [{'second': i, 'name': p['name'], 'label': p['label'], 'move': p['move'], 'beat': p['beat'], 'turnout_total_deg': p['turnout']} for i, p in enumerate(poses)]})
for k, c in enumerate(src['clips']):
    fr = c['frames']
    add_anim(f'Move{k + 1}_{c["name"]}', [i / c['fps'] for i in range(len(fr))], [f['rot'] for f in fr], [f['root'] for f in fr], 'LINEAR',
             extras={'bpm': c['bpm'], 'beats': c['beats'], 'fps': c['fps'], 'turnout_total_deg': 140})

# ---------------- document
nodes = []
for i, n in enumerate(names):
    nd = {'name': n, 'translation': [float(x) for x in bind_local[i]]}
    ch = [idx[c] for c in children[n]]
    if ch: nd['children'] = ch
    nodes.append(nd)
mesh_node = len(nodes)
nodes.append({'name': 'BalletRigStick', 'mesh': 0, 'skin': 0})
gltf = {
    'asset': {'version': '2.0', 'generator': 'ballet3d pose export (ballet_motion_edu src/core.js)',
              'extras': {'units': 'metres', 'axes': '+X figure left, +Y up, +Z forward', 'note': meta['solver']}},
    'scene': 0, 'scenes': [{'name': 'BalletRigPoses', 'nodes': [0, mesh_node]}],
    'nodes': nodes, 'meshes': [{'name': 'BalletRigStick', 'primitives': prims}], 'materials': materials,
    'skins': [{'name': 'BalletRig', 'joints': list(range(N)), 'skeleton': 0, 'inverseBindMatrices': ibm_acc}],
    'animations': animations, 'accessors': accessors, 'bufferViews': views,
}
while len(buf) % 4: buf += b'\0'
gltf['buffers'] = [{'byteLength': len(buf)}]
js = json.dumps(gltf, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
js += b' ' * (-len(js) % 4)
out = struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(buf)) + struct.pack('<II', len(js), 0x4E4F534A) + js + struct.pack('<II', len(buf), 0x004E4942) + bytes(buf)
open(sys.argv[2], 'wb').write(out)
print(sys.argv[2], len(out) // 1024, 'KB |', N, 'joints,', len(animated), 'animated |', len(animations), 'animations |', sum(len(g) for g in groups.values()), 'triangles')
