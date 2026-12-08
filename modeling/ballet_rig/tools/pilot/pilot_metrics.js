// Skin the pilot body in every TestPoses pose (three.js r128, same code path as the app would use) and measure:
//  - foot vs floor: lowest point of each foot's mesh, next to the solver's own contact points (heel / ball / toe tip)
//  - surface distortion: triangle area ratio posed/bind by region (hip & groin, knee, ankle & foot)
// usage: node pilot_metrics.js pilot.glb ballet_poses.json OUT.json
const fs = require('fs'), path = require('path');
const SP = '/tmp/claude-0/-home-claude/f5f5a00f-4cae-5447-acd5-192de1b09e95/scratchpad';
globalThis.THREE = require(path.join(SP, 'three128/package/build/three.min.js'));
eval(fs.readFileSync(path.join(SP, 'three128/package/examples/js/loaders/GLTFLoader.js'), 'utf8'));
const [, , glbPath, jsonPath, outPath] = process.argv;
const src = JSON.parse(fs.readFileSync(jsonPath, 'utf8')), names = src.meta.nodes;
const bytes = fs.readFileSync(glbPath), ab = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
new THREE.GLTFLoader().parse(ab, '', gltf => {
  const scene = gltf.scene; let body = null;
  scene.traverse(o => { if (o.isSkinnedMesh && o.geometry.attributes.color && !body) body = o; });
  const g = body.geometry, pos = g.attributes.position, si = g.attributes.skinIndex, sw = g.attributes.skinWeight, ind = g.index;
  const bones = body.skeleton.bones.map(b => b.name), J = n => bones.indexOf(n);
  const nV = pos.count, nT = ind.count / 3;
  const bind = new Float64Array(nV * 3); for (let i = 0; i < nV; i++) { bind[3 * i] = pos.getX(i); bind[3 * i + 1] = pos.getY(i); bind[3 * i + 2] = pos.getZ(i); }
  // regions by the two strongest influences
  const top2 = i => { const w = [sw.getX(i), sw.getY(i), sw.getZ(i), sw.getW(i)], j = [si.getX(i), si.getY(i), si.getZ(i), si.getW(i)];
    const o = [0, 1, 2, 3].sort((a, b) => w[b] - w[a]); return [bones[j[o[0]]], w[o[1]] > 0.15 ? bones[j[o[1]]] : null]; };
  const region = i => { const [a, b] = top2(i), s = new Set([a, b].filter(Boolean).map(n => n.replace(/_[LR]$/, '')));
    if (s.has('Ankle') || s.has('BallJoint')) return 'ankle_foot';
    if (s.has('Hip') && s.has('Knee')) return 'knee'; if (s.has('Knee')) return 'shin';
    if (s.has('Pelvis') || s.has('Lumbar_L0')) return s.has('Hip') ? 'hip_groin' : 'pelvis';
    return 'thigh'; };
  // regions are defined once, from the plain 26-joint weights, and reused for every variant (same vertex order)
  const RF = path.join(path.dirname(jsonPath), 'regions.json');
  let vreg;
  if (fs.existsSync(RF)) vreg = JSON.parse(fs.readFileSync(RF, 'utf8'));
  else { vreg = Array.from({ length: nV }, (_, i) => region(i)); fs.writeFileSync(RF, JSON.stringify(vreg)); }
  const foot = { L: [], R: [] };
  for (let i = 0; i < nV; i++) for (const s of ['L', 'R']) if (vreg[i] === 'ankle_foot' && Math.sign(bind[3 * i]) === (s === 'L' ? 1 : -1)) foot[s].push(i);
  const triArea = (P, t) => { const a = ind.getX(3 * t), b = ind.getX(3 * t + 1), c = ind.getX(3 * t + 2);
    const ux = P[3 * b] - P[3 * a], uy = P[3 * b + 1] - P[3 * a + 1], uz = P[3 * b + 2] - P[3 * a + 2], vx = P[3 * c] - P[3 * a], vy = P[3 * c + 1] - P[3 * a + 1], vz = P[3 * c + 2] - P[3 * a + 2];
    return 0.5 * Math.hypot(uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx); };
  const A0 = Float64Array.from({ length: nT }, (_, t) => triArea(bind, t));
  const treg = Array.from({ length: nT }, (_, t) => vreg[ind.getX(3 * t)]);
  const mixer = new THREE.AnimationMixer(scene), act = mixer.clipAction(gltf.animations.find(a => a.name === 'TestPoses')); act.play();
  const out = [];
  src.test_poses.forEach((p, k) => {
    mixer.setTime(k + 0.5); scene.updateMatrixWorld(true); body.skeleton.update();
    const P = new Float64Array(nV * 3), v = new THREE.Vector3();
    for (let i = 0; i < nV; i++) { body.boneTransform(i, v); v.applyMatrix4(body.matrixWorld); P[3 * i] = v.x; P[3 * i + 1] = v.y; P[3 * i + 2] = v.z; }
    const W = n => p.world[names.indexOf(n)];
    const rec = { pose: p.name, label: p.label, feet: {}, area: {} };
    for (const s of ['L', 'R']) {
      let lo = 1e9, li = -1; for (const i of foot[s]) if (P[3 * i + 1] < lo) { lo = P[3 * i + 1]; li = i; }
      if (process.env.LOW) { const A = W(`Ankle_${s}`), b = [0, 1, 2].map(c => bind[3 * li + c]);
        const sg = s === 'L' ? 1 : -1, ab = s === 'L' ? [0.085, 0.075, 0] : [-0.085, 0.075, 0];
        console.log(`   low ${p.name} ${s}: ${(lo * 1000).toFixed(1)} mm at bind (medial ${((b[0] - ab[0]) * -sg * 1000).toFixed(0)}, up ${((b[1] - ab[1]) * 1000).toFixed(0)}, fwd ${((b[2] - ab[2]) * 1000).toFixed(0)}) mm from ankle`); }
      rec.feet[s] = { mesh_lowest_mm: +(lo * 1000).toFixed(2), solver_heel_mm: +(W(`Heel_${s}`)[1] * 1000).toFixed(2),
        solver_ball_mm: +((W(`BallJoint_${s}`)[1] - 0.02) * 1000).toFixed(2), solver_tip_mm: +(W(`ToeTip_${s}`)[1] * 1000).toFixed(2) };
    }
    if (process.env.WORST && p.name === process.env.WORST) {
      const lst = []; for (let t = 0; t < nT; t++) if (treg[t] === (process.env.REG || 'pelvis')) lst.push([triArea(P, t) / A0[t], t]);
      lst.sort((a, b) => a[0] - b[0]);
      for (const [r, t] of lst.slice(0, 8)) { const a = ind.getX(3 * t); console.log('   worst', r.toFixed(3), 'bind centroid mm', [0, 1, 2].map(c => ((bind[3 * a + c] + bind[3 * ind.getX(3 * t + 1) + c] + bind[3 * ind.getX(3 * t + 2) + c]) / 3 * 1000).toFixed(0)).join(',')); }
    }
    const byReg = {};
    for (let t = 0; t < nT; t++) { const r = A0[t] > 1e-10 ? triArea(P, t) / A0[t] : 1; (byReg[treg[t]] = byReg[treg[t]] || []).push(r); }
    for (const [r, arr] of Object.entries(byReg)) { arr.sort((a, b) => a - b); const q = f => arr[Math.min(arr.length - 1, Math.floor(f * arr.length))];
      rec.area[r] = { n: arr.length, min: +arr[0].toFixed(3), p01: +q(0.01).toFixed(3), p99: +q(0.99).toFixed(3), max: +arr[arr.length - 1].toFixed(3) }; }
    out.push(rec);
  });
  fs.writeFileSync(outPath, JSON.stringify(out, null, 1));
  console.log('pose'.padEnd(26), 'foot L lowest / solver min | foot R lowest / solver min | area ratio p01/min: pelvis, hip_groin, knee, ankle_foot');
  for (const r of out) {
    const f = s => { const x = r.feet[s], smin = Math.min(x.solver_heel_mm, x.solver_ball_mm, x.solver_tip_mm); return `${x.mesh_lowest_mm.toFixed(1).padStart(6)} / ${smin.toFixed(1).padStart(6)}`; };
    const a = n => (r.area[n] ? r.area[n].p01.toFixed(2) + '/' + r.area[n].min.toFixed(2) : '-').padStart(10);
    console.log(r.pose.padEnd(26), f('L'), ' |', f('R'), ' |', a('pelvis'), a('hip_groin'), a('knee'), a('ankle_foot'));
  }
}, e => { console.error('LOAD FAILED', e); process.exit(1); });
