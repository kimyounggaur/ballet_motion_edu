"""zone metrics for a corrective at the arabesque top: area ratio p01/min and how much sharper edges bend than in the bind pose"""
import sys, numpy as np
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from posing import Rig, edge_faces, dihedral

class Eval:
    def __init__(self, rig):
        self.rig = rig; P, tris = rig.P, rig.tris
        self.ek, self.ef = edge_faces(tris); self.d0 = dihedral(P, tris, self.ef)
        self.A0 = self.area(P)
        c = P[tris].mean(1); x, y, z = c[:, 0], c[:, 1], c[:, 2]
        self.zones = {'buttock_R': (x < -0.03) & (y > 0.78) & (z < 0.02), 'cleft': (np.abs(x) < 0.03) & (y > 0.78) & (z < -0.02),
                      'crotch': (np.abs(x) < 0.04) & (y < 0.83) & (z > -0.03) & (y > 0.70)}
        ce = (P[self.ek[:, 0]] + P[self.ek[:, 1]]) / 2; x, y, z = ce[:, 0], ce[:, 1], ce[:, 2]
        self.ezones = {'buttock_R': (x < -0.03) & (y > 0.78) & (z < 0.02), 'cleft': (np.abs(x) < 0.03) & (y > 0.78) & (z < -0.02),
                       'crotch': (np.abs(x) < 0.04) & (y < 0.83) & (z > -0.03) & (y > 0.70)}
    def area(self, X):
        t = self.rig.tris; return 0.5 * np.linalg.norm(np.cross(X[t[:, 1]] - X[t[:, 0]], X[t[:, 2]] - X[t[:, 0]]), axis=1)
    def run(self, rot, root, Pb=None):
        X = self.rig.pose(rot, root, Pb); r = self.area(X) / self.A0; inc = dihedral(X, self.rig.tris, self.ef) - self.d0
        out = {}
        for k in self.zones:
            rr, ii = r[self.zones[k]], inc[self.ezones[k]]
            out[k] = (np.quantile(rr, 0.01), rr.min(), np.quantile(ii, 0.99), ii.max(), int((ii > 40).sum()))
        return out
    def show(self, tag, rot, root, Pb=None):
        o = self.run(rot, root, Pb)
        print(f'{tag:28s}' + ' | '.join(f'{k} area {a:.2f}/{b:.2f} bend p99 {c:4.0f} max {d:4.0f} n>40 {e:2d}' for k, (a, b, c, d, e) in o.items()))
