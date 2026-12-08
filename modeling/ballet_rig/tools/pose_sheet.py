"""Contact sheet of the 16 test poses, drawn from the joint positions three.js reads back out of the GLB (not from the solver),
so the picture shows what the file contains.  usage: python3 pose_sheet.py glb_positions.json ballet_poses.json OUT.png"""
import json, sys, math
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm

for f in ('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'):
    try: fm.fontManager.addfont(f)
    except Exception: pass
plt.rcParams.update({'font.family': 'Noto Sans CJK JP', 'axes.unicode_minus': False})

g = json.load(open(sys.argv[1])); src = json.load(open(sys.argv[2]))
names, parents = src['meta']['nodes'], src['meta']['parents']
idx = {n: i for i, n in enumerate(names)}
INK, MUTE, GRID = '#1f1d22', '#6b6670', '#e4e1e6'
COL = {'L': '#2a78d6', 'R': '#e8652f', 'C': '#4a4750'}
side = lambda n: 'L' if n.endswith('_L') else 'R' if n.endswith('_R') else 'C'

yaw, pitch = math.radians(38), math.radians(12)    # camera in front of the figure, toward her right side (-X), slightly above
Ry = np.array([[math.cos(yaw), 0, math.sin(yaw)], [0, 1, 0], [-math.sin(yaw), 0, math.cos(yaw)]])
Rx = np.array([[1, 0, 0], [0, math.cos(pitch), -math.sin(pitch)], [0, math.sin(pitch), math.cos(pitch)]])
M = Rx @ Ry
proj = lambda P: (np.asarray(P) @ M.T)[..., :2]   # no mirroring: her left (+X) is on screen right, as when she faces us

poses = g['poses']
cols, rows = 4, math.ceil(len(poses) / 4)
fig = plt.figure(figsize=(cols * 3.3, rows * 3.9 + 0.9), dpi=130)
fig.patch.set_facecolor('white')
for k, p in enumerate(poses):
    ax = fig.add_axes([0.01 + (k % cols) / cols, 1 - (0.9 / (rows * 3.9 + 0.9)) - (k // cols + 1) * (3.9 / (rows * 3.9 + 0.9)), 1 / cols - 0.02, 3.9 / (rows * 3.9 + 0.9) - 0.01])
    W = np.array(p['world'])
    # floor: 1 m square grid centred under the pelvis
    cx, cz = W[idx['Pelvis']][0], W[idx['Pelvis']][2]
    for u in np.linspace(-0.5, 0.5, 5):
        a = proj([[cx + u, 0, cz - 0.5], [cx + u, 0, cz + 0.5]]); b = proj([[cx - 0.5, 0, cz + u], [cx + 0.5, 0, cz + u]])
        ax.plot(a[:, 0], a[:, 1], color=GRID, lw=0.8, zorder=0); ax.plot(b[:, 0], b[:, 1], color=GRID, lw=0.8, zorder=0)
    # bones, far side first so the near limbs sit on top
    depth = lambda i: (np.asarray(W[i]) @ M.T)[2]
    segs = [(idx[parents[i]], i) for i in range(len(names)) if parents[i]]
    segs.sort(key=lambda s: depth(s[1]))
    for a, b in segs:
        P = proj([W[a], W[b]]); c = COL[side(names[b])]
        ax.plot(P[:, 0], P[:, 1], color=c, lw=3.2, solid_capstyle='round', zorder=2)
    J = proj(W)
    ax.scatter(J[:, 0], J[:, 1], s=9, color='white', edgecolor=INK, linewidth=0.6, zorder=3)
    hj = proj([W[idx['Head_HJ']] + np.array([0, 0.09, 0.01])])[0]
    ax.add_patch(plt.Circle(hj, 0.075, facecolor='white', edgecolor=COL['C'], lw=2.4, zorder=2))
    ax.set_xlim(-0.75, 0.75); ax.set_ylim(-0.12, 1.85); ax.set_aspect('equal'); ax.axis('off')
    sp = src['test_poses'][k]
    sub = '모든 관절 회전 0 = Blender의 Rest Pose' if sp['move'] is None else f"{sp['move']} · {sp['beat']:.2f}박 · 턴아웃 {sp['turnout']}°"
    ax.text(0.0, 1.0, f"{k:02d}초  {sp['label']}", transform=ax.transAxes, fontsize=10.5, color=INK, weight='bold', va='top')
    ax.text(0.0, 0.93, sub, transform=ax.transAxes, fontsize=8.5, color=MUTE, va='top')
fig.text(0.012, 1 - 0.35 / (rows * 3.9 + 0.9), 'TestPoses 애니메이션 — 1초마다 자세 하나 (24fps면 24프레임씩) · 앞오른쪽 위에서 본 모습 · 파랑 = 왼쪽(+X), 주황 = 오른쪽(−X, 탄듀·아라베스크의 작업 다리)',
         fontsize=12, color=INK, weight='bold', va='center')
fig.savefig(sys.argv[3], facecolor='white')
print(sys.argv[3])
