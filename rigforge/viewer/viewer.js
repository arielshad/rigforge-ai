/* RigForge 3D viewer. Needs THREE (r147 UMD), THREE.GLTFLoader and THREE.OrbitControls.
 *
 *   const v = RigViewer(hostElement, {onHover})
 *   await v.show({input, output, parts, clips, mode})   // input/output: ArrayBuffer or URL
 *   v.setMode('input' | 'output'); v.play('Wheel_Spin'); v.stop(); v.setPivots(bool)
 *
 * Blender's canonical frame (Z up, front -Y, left +X) arrives in glTF as Y up, front +Z, left +X.
 */
(function () {
  const ROLE_COLORS = {
    body: 0x8e9ac4, wheel: 0x4fc1c6, rotor: 0xf7e463, turret: 0x3b4fd8, barrel: 0xe8452c,
    track: 0x5d6788, door: 0xf2a35e, other: 0xb0b0b0,
  };
  const toGltf = (v) => new THREE.Vector3(v[0], v[2], -v[1]);

  function RigViewer(host, opts = {}) {
    if (THREE.ColorManagement) THREE.ColorManagement.legacyMode = false;  // hex colours are sRGB
    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setClearColor(0x000000, 0);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.outputEncoding = THREE.sRGBEncoding;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    host.appendChild(renderer.domElement);
    renderer.domElement.style.display = 'block';
    renderer.domElement.style.width = '100%';
    renderer.domElement.style.height = '100%';

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(35, 1, 0.01, 1000);
    const controls = new THREE.OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    scene.add(new THREE.HemisphereLight(0xdfe6ff, 0x26305e, 0.75));
    const sun = new THREE.DirectionalLight(0xffffff, 1.1);
    sun.castShadow = true;
    sun.shadow.mapSize.set(2048, 2048);
    scene.add(sun, sun.target);
    const ground = new THREE.Mesh(new THREE.CircleGeometry(1, 96),
      new THREE.ShadowMaterial({ opacity: 0.35 }));
    ground.rotation.x = -Math.PI / 2;
    ground.receiveShadow = true;
    scene.add(ground);
    let grid = null;

    const loader = new THREE.GLTFLoader();
    const clock = new THREE.Clock();
    let roots = { input: null, output: null }, mixer = null, gltfOut = null, mode = 'output';
    let current = null, pivots = [], showPivots = true, clipsMeta = [], partsByName = {};

    function load(src) {
      return new Promise((resolve, reject) => {
        if (src instanceof ArrayBuffer) loader.parse(src, '', resolve, reject);
        else loader.load(src, resolve, undefined, reject);
      });
    }

    function frame(obj) {
      const box = new THREE.Box3().setFromObject(obj);
      const size = box.getSize(new THREE.Vector3()), c = box.getCenter(new THREE.Vector3());
      const r = Math.max(size.x, size.y, size.z) || 1;
      // glTF axes back to the asset's: length along Z (front-back), width X, height Y
      if (opts.onFrame) opts.onFrame({ length: size.z, width: size.x, height: size.y });
      ground.scale.setScalar(r * 1.6);
      ground.position.set(c.x, box.min.y - r * 0.002, c.z);
      if (grid) scene.remove(grid);
      grid = new THREE.GridHelper(r * 3, 30, 0x2e3a78, 0x1c2550);
      grid.position.set(c.x, box.min.y - r * 0.003, c.z);
      scene.add(grid);
      // three-quarter view from front-left (+Z is the front, +X the asset's left)
      const d = r * 1.9;
      camera.position.set(c.x + d * 0.62, c.y + d * 0.42, c.z + d * 0.72);
      camera.near = r / 200; camera.far = r * 50; camera.updateProjectionMatrix();
      controls.target.copy(c); controls.update();
      sun.position.set(c.x + r * 1.2, c.y + r * 2.2, c.z + r * 1.6);
      sun.target.position.copy(c);
      const s = sun.shadow.camera; s.left = s.bottom = -r * 1.5; s.right = s.top = r * 1.5;
      s.near = 0.01; s.far = r * 8; s.updateProjectionMatrix();
    }

    function paint(root, colorFor) {
      root.traverse((o) => {
        if (!o.isMesh) return;
        if (/^Icosphere/.test(o.name)) { o.visible = false; return; }
        o.material = new THREE.MeshStandardMaterial({
          color: colorFor(o), roughness: 0.55, metalness: 0.15, flatShading: true,
        });
        o.castShadow = true; o.receiveShadow = true;
      });
    }

    function meshName(o) {
      // GLTFLoader names a mesh after its node; multi-primitive meshes add a group level
      let n = o;
      while (n && !partsByName[n.name] && n.parent) n = n.parent;
      return n && partsByName[n.name] ? n.name : o.name;
    }

    function addPivots(root) {
      pivots.forEach((p) => p.removeFromParent());
      pivots = [];
      root.updateMatrixWorld(true);
      const box = new THREE.Box3().setFromObject(root);
      const r = box.getSize(new THREE.Vector3()).length() || 1;
      const bones = {};
      root.traverse((o) => { if (o.isBone) bones[o.name] = o; });
      Object.values(partsByName).forEach((p) => {
        if (!p.joint || !bones[p.bone]) return;
        const bone = bones[p.bone];
        const q = bone.getWorldQuaternion(new THREE.Quaternion()).invert();
        const s = bone.getWorldScale(new THREE.Vector3());
        const g = new THREE.Group();
        const dot = new THREE.Mesh(new THREE.SphereGeometry(r * 0.014 / s.x, 16, 12),
          new THREE.MeshBasicMaterial({ color: 0xf7e463, depthTest: false }));
        dot.renderOrder = 10;
        const dir = toGltf(p.joint.axis).normalize().applyQuaternion(q);
        const arrow = new THREE.ArrowHelper(dir, new THREE.Vector3(), r * 0.13 / s.x, 0xf7e463,
          r * 0.035 / s.x, r * 0.018 / s.x);
        arrow.traverse((m) => { if (m.material) { m.material.depthTest = false; m.renderOrder = 10; } });
        g.add(dot, arrow);
        g.visible = showPivots && mode === 'output';
        bone.add(g);
        pivots.push(g);
      });
    }

    async function show(c) {
      stop();
      Object.values(roots).forEach((r) => r && scene.remove(r));
      roots = { input: null, output: null };
      partsByName = {};
      (c.parts || []).forEach((p) => { partsByName[p.name] = p; });
      clipsMeta = c.clips || [];
      if (c.output) {
        gltfOut = await load(c.output);
        roots.output = gltfOut.scene;
        paint(roots.output, (o) => ROLE_COLORS[(partsByName[meshName(o)] || {}).role] || ROLE_COLORS.other);
        roots.output.traverse((o) => { if (o.isBone) o.userData.rest = o.quaternion.clone(); });
        mixer = new THREE.AnimationMixer(roots.output);
        addPivots(roots.output);
      } else { gltfOut = null; mixer = null; }
      if (c.input) {
        const g = await load(c.input);
        roots.input = g.scene;
        paint(roots.input, () => 0xc9cfdf);
      }
      setMode(c.mode || (roots.output ? 'output' : 'input'), true);
    }

    function setMode(m, refit) {
      mode = roots[m] ? m : (roots.output ? 'output' : 'input');
      Object.entries(roots).forEach(([k, r]) => {
        if (!r) return;
        if (k === mode) scene.add(r); else scene.remove(r);
      });
      pivots.forEach((p) => { p.visible = showPivots && mode === 'output'; });
      if (mode !== 'output') stop();
      if (roots[mode] && (refit || !current)) frame(roots[mode]);
      current = roots[mode];
      return mode;
    }

    function play(name) {
      if (!mixer || !gltfOut) return;
      if (mode !== 'output') setMode('output');
      mixer.stopAllAction();
      const clip = gltfOut.animations.find((a) => a.name.split('|').pop() === name);
      if (!clip) return;
      const meta = clipsMeta.find((x) => x.name === name) || {};
      const act = mixer.clipAction(clip);
      act.reset();
      if (meta.loop) act.setLoop(THREE.LoopRepeat, Infinity);
      else { act.setLoop(THREE.LoopPingPong, Infinity); }
      act.play();
    }

    function stop() {
      if (mixer) { mixer.stopAllAction(); }
      if (roots.output) roots.output.traverse((o) => { if (o.isBone && o.userData.rest) o.quaternion.copy(o.userData.rest); });
    }

    function setPivots(on) { showPivots = on; pivots.forEach((p) => { p.visible = on && mode === 'output'; }); }

    const ray = new THREE.Raycaster(), ptr = new THREE.Vector2();
    renderer.domElement.addEventListener('pointermove', (e) => {
      if (!opts.onHover || !current) return;
      const b = renderer.domElement.getBoundingClientRect();
      ptr.set(((e.clientX - b.left) / b.width) * 2 - 1, -((e.clientY - b.top) / b.height) * 2 + 1);
      ray.setFromCamera(ptr, camera);
      const hit = ray.intersectObject(current, true).find((h) => h.object.isMesh && h.object.visible);
      opts.onHover(hit && mode === 'output' ? partsByName[meshName(hit.object)] || null : null, e);
    });
    renderer.domElement.addEventListener('pointerleave', () => opts.onHover && opts.onHover(null));

    function resize() {
      const w = host.clientWidth, h = host.clientHeight;
      if (!w || !h) return;
      renderer.setSize(w, h, false);
      camera.aspect = w / h; camera.updateProjectionMatrix();
    }
    const ro = new ResizeObserver(resize);
    ro.observe(host);
    resize();
    renderer.setAnimationLoop(() => {
      const dt = clock.getDelta();
      if (mixer) mixer.update(dt);
      controls.update();
      renderer.render(scene, camera);
    });
    return { show, setMode, play, stop, setPivots, get mode() { return mode; }, ROLE_COLORS };
  }
  window.RigViewer = RigViewer;
  window.RigViewer.ROLE_COLORS = ROLE_COLORS;
})();
