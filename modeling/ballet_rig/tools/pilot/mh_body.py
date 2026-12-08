"""MakeHuman / MPFB 2 (CC0) base mesh + macro targets -> a young female dancer body, in metres, with joint centres from
the helper 'joint-*' cubes and game-engine rig weights.  Reads the downloaded asset files only as data.
Coordinates match ours: +X = figure's left, +Y up, +Z forward."""
import gzip, json, os
import numpy as np

DATA = '/tmp/claude-0/-home-claude/f5f5a00f-4cae-5447-acd5-192de1b09e95/scratchpad/ext/mpfb2/src/mpfb/data'

def load_obj(path=os.path.join(DATA, '3dobjs/base.obj')):
    V, groups, cur = [], {}, None
    for line in open(path):
        if line.startswith('v '): V.append([float(x) for x in line.split()[1:4]])
        elif line.startswith('g '): cur = line.split(None, 1)[1].strip(); groups.setdefault(cur, [])
        elif line.startswith('f '): groups[cur].append([int(t.split('/')[0]) - 1 for t in line.split()[1:]])
    return np.array(V, dtype=np.float64), groups

def load_target(rel):
    off = {}
    with gzip.open(os.path.join(DATA, 'targets/macrodetails', rel), 'rt') as f:
        for line in f:
            p = line.split()
            if len(p) == 4 and not line.startswith('#'): off[int(p[0])] = (float(p[1]), float(p[2]), float(p[3]))
    return off

def macro_targets(muscle=0.6, weight=0.35, ideal=0.6, races=(1 / 3, 1 / 3, 1 / 3)):
    """MakeHuman macro-modifier style weights for a young adult female (age 25)."""
    def tri(x):   # slider 0..1 -> weights of min / average / max
        return {'min': max(0.0, 1 - 2 * x), 'average': 1 - abs(2 * x - 1), 'max': max(0.0, 2 * x - 1)}
    mw, ww = tri(muscle), tri(weight)
    out = [(f'{r}-female-young.target.gz', w) for r, w in zip(('african', 'asian', 'caucasian'), races) if w]
    for m, a in mw.items():
        for b, c in ww.items():
            if a * c > 0:
                out.append((f'universal-female-young-{m}muscle-{b}weight.target.gz', a * c))
                if ideal > 0: out.append((f'proportions/female-young-{m}muscle-{b}weight-idealproportions.target.gz', a * c * ideal))
    return out

def build(muscle=0.6, weight=0.35, ideal=0.6):
    V, groups = load_obj()
    for rel, w in macro_targets(muscle, weight, ideal):
        for i, d in load_target(rel).items(): V[i] += w * np.array(d)
    V *= 0.1                                    # decimetres -> metres
    joints = {g[6:]: V[sorted({i for f in fs for i in f})].mean(0) for g, fs in groups.items() if g.startswith('joint-')}
    return V, groups, joints

def game_engine_weights():
    w = json.load(open(os.path.join(DATA, 'rigs/standard/weights.game_engine.json')))['weights']
    return {b: {int(i): float(x) for i, x in lst} for b, lst in w.items()}

if __name__ == '__main__':
    for args in ((0.5, 0.5, 0.0), (0.6, 0.35, 0.6)):
        V, groups, J = build(*args)
        body = sorted({i for f in groups['body'] for i in f}); B = V[body]
        print('muscle/weight/ideal', args, '| height %.3f m' % (B[:, 1].max() - B[:, 1].min()), '| sole y %.4f' % B[:, 1].min())
        for n in ('upper-leg', 'knee', 'ankle', 'foot-1', 'foot-2'):
            print('   l-%-10s' % n, (J['l-' + n] * 1000).round(1))
        H, K, A = J['l-upper-leg'], J['l-knee'], J['l-ankle']
        print('   hip half-width %.1f mm, thigh %.1f, shin %.1f, leg %.1f, ankle above sole %.1f mm' % (H[0] * 1000, np.linalg.norm(K - H) * 1000, np.linalg.norm(A - K) * 1000,
              (np.linalg.norm(K - H) + np.linalg.norm(A - K)) * 1000, (A[1] - B[:, 1].min()) * 1000))
    W = game_engine_weights()
    print('weighted bones', sorted(b for b in W if W[b]))
    print('max vertex index in weights', max(max(d) for d in W.values() if d))
