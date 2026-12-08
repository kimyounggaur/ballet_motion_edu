// Export solver poses onto the 26-joint reference skeleton (ballet_rig_reference): local rotations relative to the bind pose
// (all bind rotations identity, translations only), root translation, and world joint positions for checking.
// usage: node export_poses.js OUT.json
const path = require('path');
const REPO = '/home/claude/ballet_motion_edu';
globalThis.THREE = require(path.join(REPO, 'vendor/three.min.js'));
require(path.join(REPO, 'src/core.js'));
const C = globalThis.BalletCore, V3 = C.V3, Q = () => new THREE.Quaternion();
const D2R = Math.PI / 180;

// ---- reference skeleton (same names, order, hierarchy and bind translations as ballet_rig_reference.glb)
const B = C.BODY, A15 = 15 * D2R;
const NODES = ['Pelvis', 'Lumbar_L0', 'Thorax_T12', 'Neck_C7', 'Head_HJ', 'HeadTop_target'];
const PARENT = { Pelvis: null, Lumbar_L0: 'Pelvis', Thorax_T12: 'Lumbar_L0', Neck_C7: 'Thorax_T12', Head_HJ: 'Neck_C7', HeadTop_target: 'Head_HJ' };
const BIND = {   // local bind translations (metres)
  Pelvis: V3(0, B.thigh + B.shin + B.ankleH, 0), Lumbar_L0: B.lumbarJ.clone(), Thorax_T12: V3(0, B.lumbarLen, 0),
  Neck_C7: B.thoraxTop.clone(), Head_HJ: B.neck.clone(), HeadTop_target: V3(0, 0.18, 0),
};
const armDir = sg => V3(sg * Math.sin(A15), -Math.cos(A15), 0);
for (const [s, sg] of [['L', 1], ['R', -1]]) {
  for (const n of ['Hip', 'Knee', 'Ankle', 'Heel', 'BallJoint', 'ToeTip', 'Shoulder', 'Elbow', 'Wrist', 'HandTip']) NODES.push(`${n}_${s}`);
  Object.assign(PARENT, { [`Hip_${s}`]: 'Pelvis', [`Knee_${s}`]: `Hip_${s}`, [`Ankle_${s}`]: `Knee_${s}`, [`Heel_${s}`]: `Ankle_${s}`, [`BallJoint_${s}`]: `Ankle_${s}`,
    [`ToeTip_${s}`]: `BallJoint_${s}`, [`Shoulder_${s}`]: 'Thorax_T12', [`Elbow_${s}`]: `Shoulder_${s}`, [`Wrist_${s}`]: `Elbow_${s}`, [`HandTip_${s}`]: `Wrist_${s}` });
  const d = armDir(sg);
  Object.assign(BIND, { [`Hip_${s}`]: V3(sg * B.hipHalf, 0, 0), [`Knee_${s}`]: V3(0, -B.thigh, 0), [`Ankle_${s}`]: V3(0, -B.shin, 0),
    [`Heel_${s}`]: B.heel.clone(), [`BallJoint_${s}`]: B.ballJ.clone(), [`ToeTip_${s}`]: B.toeTip.clone(),
    [`Shoulder_${s}`]: V3(sg * B.shoulder.x, B.shoulder.y, B.shoulder.z), [`Elbow_${s}`]: d.clone().multiplyScalar(B.upperArm),
    [`Wrist_${s}`]: d.clone().multiplyScalar(B.foreArm), [`HandTip_${s}`]: d.clone().multiplyScalar(B.hand) });
}
const LEAF = new Set(NODES.filter(n => !NODES.some(c => PARENT[c] === n)));

function basisQuat(y, zh) {   // same construction as core.js
  const Y = y.clone().normalize(), Z = zh.clone().addScaledVector(Y, -zh.dot(Y));
  if (Z.lengthSq() < 1e-10) { const t = Math.abs(Y.x) < 0.9 ? V3(1, 0, 0) : V3(0, 1, 0); Z.copy(t).addScaledVector(Y, -t.dot(Y)); }
  Z.normalize();
  const X = new THREE.Vector3().crossVectors(Y, Z);
  return new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(X, Y, Z));
}
// bind frames of the arm segments in the solver's conventions: upper/fore arm Y = towards the parent joint, Z = elbow pole
// (elbows point back in the bind A-pose); hand Y = towards the wrist, Z = palm normal (palms face the thighs in the bind pose)
const QB = {};
for (const [s, sg] of [['L', 1], ['R', -1]]) {
  const d = armDir(sg);
  QB[`arm_${s}`] = basisQuat(d.clone().negate(), V3(0, 0, -1));
  QB[`hand_${s}`] = basisQuat(d.clone().negate(), V3(-sg, 0, 0));
}

function worldRots(pose) {
  const W = { Pelvis: pose.Rp, Lumbar_L0: pose.Rl, Thorax_T12: pose.Rt, Neck_C7: pose.Rn, Head_HJ: pose.Rh };
  for (const s of ['L', 'R']) {
    const l = pose.legs[s], a = pose.arms[s];
    W[`Hip_${s}`] = l.qThigh; W[`Knee_${s}`] = l.qShin; W[`Ankle_${s}`] = l.qFoot; W[`BallJoint_${s}`] = l.qToe;
    W[`Shoulder_${s}`] = a.qUpper.clone().multiply(QB[`arm_${s}`].clone().invert());
    W[`Elbow_${s}`] = a.qFore.clone().multiply(QB[`arm_${s}`].clone().invert());
    W[`Wrist_${s}`] = a.qHand.clone().multiply(QB[`hand_${s}`].clone().invert());
  }
  for (const n of NODES) if (LEAF.has(n)) W[n] = W[PARENT[n]];
  return W;
}
function localRots(W) {
  const L = {};
  for (const n of NODES) { const p = PARENT[n]; L[n] = p ? W[p].clone().invert().multiply(W[n]).normalize() : W[n].clone().normalize(); }
  return L;
}
function fk(L, root) {   // world joint positions from local rotations + bind translations
  const Wr = {}, P = {};
  for (const n of NODES) {
    const p = PARENT[n];
    if (!p) { Wr[n] = L[n].clone(); P[n] = root.clone(); continue; }
    Wr[n] = Wr[p].clone().multiply(L[n]);
    P[n] = P[p].clone().add(BIND[n].clone().applyQuaternion(Wr[p]));
  }
  return P;
}
function solverJoints(pose) {   // the solver's own points for the same joints
  const J = { Pelvis: pose.pp, Lumbar_L0: pose.L0, Thorax_T12: pose.T12, Neck_C7: pose.C7, Head_HJ: pose.HJ };
  for (const s of ['L', 'R']) {
    const l = pose.legs[s], a = pose.arms[s];
    Object.assign(J, { [`Hip_${s}`]: l.H, [`Knee_${s}`]: l.K, [`Ankle_${s}`]: l.A, [`Heel_${s}`]: l.heelPt, [`BallJoint_${s}`]: l.ballJ, [`ToeTip_${s}`]: l.tipPt,
      [`Shoulder_${s}`]: a.S, [`Elbow_${s}`]: a.E, [`Wrist_${s}`]: a.W, [`HandTip_${s}`]: a.W.clone().add(V3(0, -B.hand, 0).applyQuaternion(a.qHand)) });
  }
  return J;
}
const r6 = x => +x.toFixed(6);
const qArr = q => [q.x, q.y, q.z, q.w].map(r6);
const vArr = v => [v.x, v.y, v.z].map(r6);

// ---- playback chain from the start of a move (what a viewer who presses play sees)
function chain(id, T, fps) {
  const def = C.MOVES.find(m => m.id === id), Cm = C.compileMove(def, T);
  const dt = (def.bpm / 60) / fps, n = Math.round(Cm.total / dt);
  let prev = null; const frames = [];
  for (let i = 0; i <= n; i++) {
    const t = i * dt, pose = C.solvePose(C.evalParams(Cm, t, { polish: true }), prev); prev = pose.warm;
    frames.push({ t, pose });
  }
  return { def, Cm, frames, dt };
}
let maxErr = 0, errAt = '';
function record(pose) {
  const W = worldRots(pose), L = localRots(W), P = fk(L, pose.pp), J = solverJoints(pose);
  for (const n of NODES) if (J[n]) { const e = P[n].distanceTo(J[n]); if (e > maxErr) { maxErr = e; errAt = n; } }
  return { root: vArr(pose.pp), rot: NODES.map(n => qArr(L[n])), world: NODES.map(n => vArr(P[n])) };
}

// ---- test poses for deformation checks (picked on the 60 fps playback chain)
const picks = [];
const within = (ch, a, b) => ch.frames.filter(f => f.t >= a - 1e-9 && f.t <= b + 1e-9);
const argBy = (fr, key, sign) => fr.reduce((best, f) => (sign * key(f) > sign * key(best) ? f : best), fr[0]);
function still(ch, a, b) {   // most settled frame in the second half of a step (smallest joint motion)
  const fr = within(ch, a + 0.5 * (b - a), b - 0.05);
  const idx = f => ch.frames.indexOf(f);
  const motion = f => { const i = idx(f), p0 = ch.frames[i - 1].pose, p1 = f.pose; let m = p0.pp.distanceTo(p1.pp);
    for (const s of ['L', 'R']) m += p0.legs[s].A.distanceTo(p1.legs[s].A) + p0.legs[s].K.distanceTo(p1.legs[s].K) + p0.arms[s].W.distanceTo(p1.arms[s].W); return m; };
  return fr.reduce((best, f) => (motion(f) < motion(best) ? f : best), fr[0]);
}
function add(name, label, move, T, f) { picks.push({ name, label, move, turnout: 2 * T, beat: r6(f.t), ...record(f.pose) }); }
const bindPose = { name: 'P00_bind', label: '기준 자세(바인드)', move: null, turnout: null, beat: null, root: vArr(BIND.Pelvis), rot: NODES.map(() => [0, 0, 0, 1]), world: null };
bindPose.world = NODES.map(n => vArr(fk(Object.fromEntries(NODES.map(m => [m, Q()])), BIND.Pelvis)[n]));
picks.push(bindPose);
for (const T of [70, 80]) {
  const sfx = T === 80 ? ' (턴아웃 160°)' : '';
  const pos = chain('positions', T, 60);
  const posSteps = T === 70
    ? [[0, 4, 'P01_first', '1번 포지션'], [4, 8, 'P02_second', '2번 포지션'], [8, 12, 'P03_third', '3번 포지션'], [12, 16, 'P04_fourth', '4번 포지션'], [16, 20, 'P05_fifth', '5번 포지션']]
    : [[0, 4, 'P13_first_t160', '1번 포지션'], [16, 20, 'P14_fifth_t160', '5번 포지션']];
  for (const [a, b, nm, lb] of posSteps) add(nm, lb + sfx, 'positions', T, still(pos, a, b));
  const gp = chain('grand-plie', T, 60);
  const gpLow = argBy(within(gp, 5, 9), f => f.pose.pp.y, -1);
  if (T === 70) {
    const dp = chain('demi-plie', T, 60);
    add('P06_demi_plie_low', '드미 플리에 최저점', 'demi-plie', T, argBy(within(dp, 4, 7), f => f.pose.pp.y, -1));
    add('P07_grand_plie_low', '그랑 플리에 최저점', 'grand-plie', T, gpLow);
    const rv = chain('releve', T, 60);
    add('P08_releve_top', '를르베 최고점', 'releve', T, argBy(within(rv, 5, 8), f => f.pose.pp.y, 1));
    const td = chain('tendu', T, 60);
    add('P09_tendu_front', '탄듀 앞 끝점', 'tendu', T, argBy(within(td, 4, 6), f => f.pose.legs.R.A.z, 1));
    add('P10_tendu_side', '탄듀 옆 끝점', 'tendu', T, argBy(within(td, 6, 8), f => -f.pose.legs.R.A.x, 1));
    add('P11_tendu_back', '탄듀 뒤 끝점', 'tendu', T, argBy(within(td, 8, 10), f => f.pose.legs.R.A.z, -1));
    const ar = chain('arabesque', T, 60);
    add('P12_arabesque_top', '아라베스크 최고점', 'arabesque', T, argBy(within(ar, 6, 10), f => f.pose.legs.R.A.y, 1));
  } else {
    add('P15_grand_plie_low_t160', '그랑 플리에 최저점 (턴아웃 160°)', 'grand-plie', T, gpLow);
  }
}
picks.sort((a, b) => a.name.localeCompare(b.name));

// ---- whole-move clips at 30 fps (turnout 140°, polish on, played from the start)
const clips = [];
for (const m of C.MOVES) {
  const ch = chain(m.id, 70, 30);
  clips.push({ name: m.id, title: m.title || m.id, bpm: m.bpm, fps: 30, beats: ch.Cm.total, seconds: r6(ch.Cm.total * 60 / m.bpm),
    frames: ch.frames.map(f => { const r = record(f.pose); return { beat: r6(f.t), root: r.root, rot: r.rot }; }) });
}

const out = {
  meta: {
    units: 'metres', axes: '+X figure left, +Y up, +Z forward', rotation: 'local quaternion [x,y,z,w] relative to the bind pose (bind rotations are identity)',
    solver: 'ballet_motion_edu src/core.js (stage-5 candidate), polish on', nodes: NODES, parents: NODES.map(n => PARENT[n]),
    bind_translation: NODES.map(n => vArr(BIND[n])), fk_check_max_error_m: maxErr, fk_check_worst_joint: errAt,
  },
  test_poses: picks, clips,
};
require('fs').writeFileSync(process.argv[2], JSON.stringify(out));
console.log('poses', picks.length, picks.map(p => `${p.name}@${p.beat}`).join(' '));
console.log('clips', clips.map(c => `${c.name}:${c.frames.length}f/${c.seconds}s`).join(' '));
console.log('FK vs solver max error', (maxErr * 1000).toExponential(2), 'mm at', errAt);
