// End-to-end check: solver -> JSON -> GLB -> three.js r128 GLTFLoader + AnimationMixer -> bone world positions,
// compared with (a) the joint positions stored for the test poses and (b) the solver itself re-run for every move clip.
// Also checks skinning: every stick-figure vertex lands where its (single) joint carries it.
// usage: node verify_glb.js ballet_rig_poses.glb ballet_poses.json OUT_positions.json
const fs = require('fs'), path = require('path');
const SP = '/tmp/claude-0/-home-claude/f5f5a00f-4cae-5447-acd5-192de1b09e95/scratchpad';
globalThis.THREE = require(path.join(SP, 'three128/package/build/three.min.js'));
eval(fs.readFileSync(path.join(SP, 'three128/package/examples/js/loaders/GLTFLoader.js'), 'utf8'));
require('/home/claude/ballet_motion_edu/src/core.js');
const C = globalThis.BalletCore;
const [, , glbPath, jsonPath, outPath] = process.argv;
const src = JSON.parse(fs.readFileSync(jsonPath, 'utf8')), names = src.meta.nodes;
const bytes = fs.readFileSync(glbPath), ab = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);

new THREE.GLTFLoader().parse(ab, '', gltf => {
  const scene = gltf.scene;
  let mesh = null; scene.traverse(o => { if (o.isSkinnedMesh && !mesh) mesh = o; });
  const node = {}; scene.traverse(o => { if (names.includes(o.name)) node[o.name] = o; });
  console.log('loaded: clips', gltf.animations.map(a => `${a.name}(${a.duration.toFixed(2)}s)`).join(' '), '| bones found', Object.keys(node).length, '| skinned mesh', !!mesh, mesh && mesh.skeleton.bones.length);
  const mixer = new THREE.AnimationMixer(scene);
  const clip = n => gltf.animations.find(a => a.name === n);
  const wp = n => node[n].getWorldPosition(new THREE.Vector3());
  function poseAt(clipName, t) {
    mixer.stopAllAction(); mixer.uncacheRoot(scene);
    const act = mixer.clipAction(clip(clipName)); act.play(); mixer.setTime(t); scene.updateMatrixWorld(true);
  }
  // (a) test poses
  let errA = 0; const out = { poses: [] };
  src.test_poses.forEach((p, i) => {
    poseAt('TestPoses', i + 0.5);
    const P = names.map(n => wp(n));
    names.forEach((n, k) => { errA = Math.max(errA, P[k].distanceTo(new THREE.Vector3(...p.world[k]))); });
    out.poses.push({ name: p.name, label: p.label, world: P.map(v => [v.x, v.y, v.z]) });
  });
  console.log(`(a) test poses: max |GLB joint - stored joint| = ${(errA * 1000).toFixed(4)} mm over ${src.test_poses.length} poses x ${names.length} joints`);
  // (b) whole clips vs the solver re-run from the start of each move
  const solverPts = pose => {
    const J = { Pelvis: pose.pp, Lumbar_L0: pose.L0, Thorax_T12: pose.T12, Neck_C7: pose.C7, Head_HJ: pose.HJ };
    for (const s of ['L', 'R']) { const l = pose.legs[s], a = pose.arms[s];
      Object.assign(J, { [`Hip_${s}`]: l.H, [`Knee_${s}`]: l.K, [`Ankle_${s}`]: l.A, [`Heel_${s}`]: l.heelPt, [`BallJoint_${s}`]: l.ballJ, [`ToeTip_${s}`]: l.tipPt,
        [`Shoulder_${s}`]: a.S, [`Elbow_${s}`]: a.E, [`Wrist_${s}`]: a.W }); }
    return J;
  };
  let errB = 0, nB = 0, worstB = '';
  src.clips.forEach((c, k) => {
    const def = C.MOVES.find(m => m.id === c.name), Cm = C.compileMove(def, 70), dt = (def.bpm / 60) / c.fps;
    let prev = null;
    for (let i = 0; i < c.frames.length; i++) {
      const pose = C.solvePose(C.evalParams(Cm, i * dt, { polish: true }), prev); prev = pose.warm;
      if (i % 5) continue;
      poseAt(`Move${k + 1}_${c.name}`, i / c.fps);
      const J = solverPts(pose);
      for (const n of Object.keys(J)) { const e = wp(n).distanceTo(J[n]); nB++; if (e > errB) { errB = e; worstB = `${c.name} frame ${i} ${n}`; } }
    }
  });
  console.log(`(b) move clips: max |GLB joint - solver joint| = ${(errB * 1000).toFixed(4)} mm over ${nB} joint samples (worst: ${worstB})`);
  // (c) skinning: each vertex should equal R_world(joint) * (v_bind - joint_bind) + joint_world (all three primitives)
  const meshes = []; scene.traverse(o => { if (o.isSkinnedMesh) meshes.push(o); });
  const bindW = {}; { const bl = src.meta.bind_translation, par = src.meta.parents; names.forEach((n, i) => { const p = par[i]; bindW[n] = new THREE.Vector3(...bl[i]).add(p ? bindW[p] : new THREE.Vector3()); }); }
  let errC = 0, nC = 0;
  for (const pi of [7, 11, 12, 15]) {
    poseAt('TestPoses', pi + 0.5);
    for (const m of meshes) {
      m.skeleton.update();
      const pos = m.geometry.attributes.position, ji = m.geometry.attributes.skinIndex;
      for (let v = 0; v < pos.count; v++) {
        const name = m.skeleton.bones[ji.getX(v)].name;
        const vb = new THREE.Vector3().fromBufferAttribute(pos, v);
        const expect = vb.clone().sub(bindW[name]).applyQuaternion(node[name].getWorldQuaternion(new THREE.Quaternion())).add(wp(name));
        errC = Math.max(errC, m.boneTransform(v, new THREE.Vector3()).applyMatrix4(m.matrixWorld).distanceTo(expect)); nC++;
      }
    }
  }
  console.log(`(c) skinning: max vertex error = ${(errC * 1000).toFixed(4)} mm over ${nC} vertex samples (${meshes.length} skinned primitives, 4 poses)`);
  fs.writeFileSync(outPath, JSON.stringify(out));
}, e => { console.error('LOAD FAILED', e); process.exit(1); });
