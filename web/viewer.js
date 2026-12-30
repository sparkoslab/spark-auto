// The 3D viewer. Builds the vehicle from vehicle.json: either simple shapes ("primitives")
// or the named nodes of a .glb file. Everything it loads comes from this server.
import * as THREE from 'three';
import { OrbitControls } from './vendor/three/OrbitControls.js';
import { GLTFLoader } from './vendor/three/GLTFLoader.js';

const DEG = Math.PI / 180;
const SELECT_GLOW = new THREE.Color('#35c8ff');
const FAULT_GLOW = new THREE.Color('#ff5a36');
const XRAY_OPACITY = 0.1;

function ease(t) { return t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2; }

export class Viewer {
  constructor(canvas) {
    this.canvas = canvas;
    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.setClearColor('#07080b');
    this.scene = new THREE.Scene();
    this.scene.fog = new THREE.Fog('#07080b', 600, 1600);
    this.camera = new THREE.PerspectiveCamera(38, 1, 1, 5000);
    this.controls = new OrbitControls(this.camera, canvas);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.08;
    this.controls.maxPolarAngle = Math.PI * 0.94;
    this.controls.addEventListener('change', () => { this.dirty = true; });

    this.scene.add(new THREE.HemisphereLight('#cfe3ff', '#0b0d12', 1.15));
    const key = new THREE.DirectionalLight('#ffffff', 2.1); key.position.set(180, 320, 240); this.scene.add(key);
    const rim = new THREE.DirectionalLight('#6fb7ff', 1.1); rim.position.set(-260, 160, -220); this.scene.add(rim);

    this.root = new THREE.Group();
    this.scene.add(this.root);
    this.parts = new Map();       // part id -> { def, objects, meshes, explode, hinge }
    this.selected = null;
    this.faults = new Set();
    this.state = { explode: 0, hood: 0, xray: false };
    this.target = { explode: 0, hood: 0 };
    this.fly = null;
    this.dirty = true;
    this.frames = 0;
    this.onPick = () => {};

    this._watchPointer();
    new ResizeObserver(() => this.resize()).observe(canvas.parentElement);
    this.resize();
    this._tick = this._tick.bind(this);
    requestAnimationFrame(this._tick);
  }

  // ---------- loading ----------

  async load(vehicle) {
    this.vehicle = vehicle;
    const groupColor = Object.fromEntries((vehicle.groups || []).map(g => [g.id, g.color]));
    if (vehicle.model.type === 'glb') await this._loadGlb(vehicle, groupColor);
    else this._buildPrimitives(vehicle, groupColor);

    this.root.updateMatrixWorld(true);
    this.box = new THREE.Box3().setFromObject(this.root);
    this.size = this.box.getSize(new THREE.Vector3());
    this.center = this.box.getCenter(new THREE.Vector3());
    const reach = Math.max(this.size.x, this.size.y, this.size.z);

    for (const part of this.parts.values()) {
      for (const o of part.objects) {
        o.updateMatrixWorld(true);
        o.userData.homeWorld = o.matrixWorld.clone();
        o.userData.parentInverse = o.parent.matrixWorld.clone().invert();
      }
      if (part.def.explode) part.explode = new THREE.Vector3(...part.def.explode);
      else {   // no direction given: push the part straight out from the middle of the vehicle
        const c = new THREE.Box3(); part.objects.forEach(o => c.expandByObject(o));
        const out = c.getCenter(new THREE.Vector3()).sub(this.center);
        part.explode = out.lengthSq() < 1e-6 ? new THREE.Vector3(0, reach * 0.3, 0) : out.normalize().multiplyScalar(reach * 0.3);
      }
      if (part.def.hinge) {
        part.hinge = { pivot: new THREE.Vector3(...part.def.hinge.pivot), axis: new THREE.Vector3(...part.def.hinge.axis).normalize(), angle: part.def.hinge.angle * DEG };
      }
    }

    const grid = new THREE.GridHelper(reach * 6, 60, '#1b2330', '#10141c');
    grid.position.set(this.center.x, this.box.min.y - 0.05, this.center.z);
    this.scene.add(grid);
    this.camera.near = reach / 200; this.camera.far = reach * 30; this.camera.updateProjectionMatrix();
    this.scene.fog.near = reach * 3; this.scene.fog.far = reach * 9;
    this.controls.minDistance = reach * 0.15; this.controls.maxDistance = reach * 6;
    this.resetView(false);
    this._paint();
  }

  _material(color) {
    return new THREE.MeshStandardMaterial({ color, metalness: 0.45, roughness: 0.5 });
  }

  _register(def, objects) {
    const meshes = [];
    for (const o of objects) o.traverse(m => { if (m.isMesh) { m.userData.partId = def.id; meshes.push(m); } });
    for (const m of meshes) {   // each part gets its own materials so highlighting one never changes another
      m.material = Array.isArray(m.material) ? m.material.map(x => x.clone()) : m.material.clone();
      for (const mat of [].concat(m.material)) mat.userData.base = { opacity: mat.opacity, transparent: mat.transparent, depthWrite: mat.depthWrite, emissive: mat.emissive ? mat.emissive.clone() : null };
    }
    this.parts.set(def.id, { def, objects, meshes });
  }

  _buildPrimitives(vehicle, groupColor) {
    for (const def of vehicle.parts) {
      const group = new THREE.Group(); group.name = def.id;
      for (const s of def.shapes) {
        let geo;
        if (s.type === 'box') geo = new THREE.BoxGeometry(...s.size);
        else if (s.type === 'cylinder') geo = new THREE.CylinderGeometry(s.size[0], s.size[0], s.size[1], 40);
        else geo = new THREE.SphereGeometry(s.size[0], 32, 20);
        const mesh = new THREE.Mesh(geo, this._material(s.color || groupColor[def.group] || '#8a93a3'));
        mesh.position.set(...s.pos);
        if (s.rot) mesh.rotation.set(s.rot[0] * DEG, s.rot[1] * DEG, s.rot[2] * DEG);
        const edges = new THREE.LineSegments(new THREE.EdgesGeometry(geo, 30), new THREE.LineBasicMaterial({ color: '#0a0c10', transparent: true, opacity: 0.55 }));
        mesh.add(edges);
        group.add(mesh);
      }
      this.root.add(group);
      this._register(def, [group]);
    }
  }

  async _loadGlb(vehicle, groupColor) {
    const gltf = await new GLTFLoader().loadAsync('/vehicle-model.glb');
    this.root.add(gltf.scene);
    const byName = new Map();
    gltf.scene.traverse(o => {
      if (!o.name) return;
      byName.set(o.name, o);
      if (o.userData && o.userData.name) byName.set(o.userData.name, o);   // the loader keeps the file's exact name here
    });
    this.missing = [];
    for (const def of vehicle.parts) {
      const names = [].concat(def.mesh || []);
      const objects = names.map(n => byName.get(n) || byName.get(THREE.PropertyBinding.sanitizeNodeName(n))).filter(Boolean);
      if (objects.length !== names.length) this.missing.push(def.id);
      if (objects.length) this._register(def, objects);
    }
  }

  // ---------- state ----------

  setExplode(amount) { this.target.explode = Math.min(1, Math.max(0, amount)); }
  setHood(open) { this.target.hood = open ? 1 : 0; }
  setXray(on) { this.state.xray = !!on; this._paint(); }

  select(id) { this.selected = this.parts.has(id) ? id : null; this._paint(); }
  setFaults(ids) { this.faults = new Set(ids.filter(id => this.parts.has(id))); this._paint(); }

  _paint() {
    for (const [id, part] of this.parts) {
      const ghost = this.state.xray && part.def.xray && id !== this.selected;
      const glow = id === this.selected ? SELECT_GLOW : this.faults.has(id) ? FAULT_GLOW : null;
      for (const mesh of part.meshes) {
        for (const mat of [].concat(mesh.material)) {
          const base = mat.userData.base;
          mat.transparent = ghost || base.transparent;
          mat.opacity = ghost ? XRAY_OPACITY : base.opacity;
          mat.depthWrite = ghost ? false : base.depthWrite;
          if (mat.emissive) { if (glow) { mat.emissive.copy(glow); mat.emissiveIntensity = 0.75; } else { mat.emissive.copy(base.emissive); mat.emissiveIntensity = 1; } }
          mat.needsUpdate = true;
        }
        mesh.renderOrder = ghost ? 2 : 0;
        for (const child of mesh.children) if (child.isLineSegments) child.visible = !ghost;
      }
    }
    this.dirty = true;
  }

  _pose() {
    const e = ease(this.state.explode), h = ease(this.state.hood);
    const move = new THREE.Matrix4(), turn = new THREE.Matrix4(), m = new THREE.Matrix4(), q = new THREE.Quaternion();
    for (const part of this.parts.values()) {
      move.makeTranslation(part.explode.x * e, part.explode.y * e, part.explode.z * e);
      if (part.hinge && h > 0) {
        q.setFromAxisAngle(part.hinge.axis, part.hinge.angle * h);
        turn.makeTranslation(part.hinge.pivot.x, part.hinge.pivot.y, part.hinge.pivot.z)
          .multiply(m.makeRotationFromQuaternion(q))
          .multiply(new THREE.Matrix4().makeTranslation(-part.hinge.pivot.x, -part.hinge.pivot.y, -part.hinge.pivot.z));
        move.multiply(turn);
      }
      for (const o of part.objects) {
        m.copy(o.userData.parentInverse).multiply(move).multiply(o.userData.homeWorld);
        m.decompose(o.position, o.quaternion, o.scale);
      }
    }
  }

  // ---------- camera ----------

  resetView(animate = true) {
    // far enough back that the whole vehicle fits, whether the view is wide or tall
    const half = this.camera.fov * DEG / 2, narrow = Math.min(half, Math.atan(Math.tan(half) * this.camera.aspect));
    const distance = (this.size.length() / 2) / Math.sin(narrow) * 0.92;
    const to = this.center.clone().add(new THREE.Vector3(0.95, 0.55, 1.15).normalize().multiplyScalar(distance));
    this._flyTo(to, this.center.clone(), animate);
  }

  focus(id) {
    const part = this.parts.get(id);
    if (!part) return;
    const box = new THREE.Box3(); part.objects.forEach(o => box.expandByObject(o));
    const c = box.getCenter(new THREE.Vector3());
    const r = Math.max(box.getSize(new THREE.Vector3()).length(), Math.max(this.size.x, this.size.y, this.size.z) * 0.12);
    const dir = this.camera.position.clone().sub(this.controls.target).normalize();
    if (dir.y < 0.25) { dir.y = 0.35; dir.normalize(); }
    this._flyTo(c.clone().add(dir.multiplyScalar(r * 2.4)), c, true);
  }

  _flyTo(position, target, animate) {
    if (!animate) { this.camera.position.copy(position); this.controls.target.copy(target); this.controls.update(); this.dirty = true; return; }
    this.fly = { t: 0, p0: this.camera.position.clone(), p1: position, t0: this.controls.target.clone(), t1: target };
  }

  resize() {
    const box = this.canvas.parentElement.getBoundingClientRect();
    if (!box.width || !box.height) return;
    this.renderer.setSize(box.width, box.height, false);
    this.camera.aspect = box.width / box.height;
    this.camera.updateProjectionMatrix();
    this.dirty = true;
  }

  // ---------- picking ----------

  _watchPointer() {
    let down = null;
    this.canvas.addEventListener('pointerdown', e => { down = { x: e.clientX, y: e.clientY }; });
    this.canvas.addEventListener('pointerup', e => {
      if (!down || Math.hypot(e.clientX - down.x, e.clientY - down.y) > 6) return;   // that was a drag, not a tap
      this.onPick(this.pickAt(e.clientX, e.clientY));
    });
  }

  pickAt(clientX, clientY) {
    const r = this.canvas.getBoundingClientRect();
    const point = new THREE.Vector2(((clientX - r.left) / r.width) * 2 - 1, -((clientY - r.top) / r.height) * 2 + 1);
    const ray = new THREE.Raycaster(); ray.setFromCamera(point, this.camera);
    const meshes = [];
    for (const [id, part] of this.parts) {
      if (this.state.xray && part.def.xray && id !== this.selected) continue;   // click through see-through panels
      meshes.push(...part.meshes);
    }
    const hit = ray.intersectObjects(meshes, false)[0];
    return hit ? hit.object.userData.partId : null;
  }

  // where a part sits on the screen, in page pixels (used by the tests)
  screenPoint(id) {
    const part = this.parts.get(id);
    if (!part) return null;
    const box = new THREE.Box3(); part.objects.forEach(o => box.expandByObject(o));
    const p = box.getCenter(new THREE.Vector3()).project(this.camera);
    const r = this.canvas.getBoundingClientRect();
    return { x: r.left + (p.x + 1) / 2 * r.width, y: r.top + (1 - p.y) / 2 * r.height };
  }

  stats() {
    let triangles = 0, meshes = 0;
    for (const part of this.parts.values()) for (const m of part.meshes) {
      meshes++; const g = m.geometry; triangles += (g.index ? g.index.count : g.attributes.position.count) / 3;
    }
    return { parts: this.parts.size, meshes, triangles, frames: this.frames, missing: this.missing || [], explode: this.state.explode, hood: this.state.hood, xray: this.state.xray };
  }

  // ---------- frame loop: only draws when something changed ----------

  _tick() {
    requestAnimationFrame(this._tick);
    let moving = false;
    for (const key of ['explode', 'hood']) {
      const gap = this.target[key] - this.state[key];
      if (Math.abs(gap) > 0.001) { this.state[key] += Math.sign(gap) * Math.min(Math.abs(gap), 0.045); moving = true; }
      else if (gap !== 0) { this.state[key] = this.target[key]; moving = true; }
    }
    if (moving && this.parts.size) this._pose();
    if (this.fly) {
      this.fly.t = Math.min(1, this.fly.t + 0.045);
      const k = ease(this.fly.t);
      this.camera.position.lerpVectors(this.fly.p0, this.fly.p1, k);
      this.controls.target.lerpVectors(this.fly.t0, this.fly.t1, k);
      if (this.fly.t >= 1) this.fly = null;
      moving = true;
    }
    if (this.controls.update() || moving || this.dirty) {
      this.renderer.render(this.scene, this.camera);
      this.frames++;
      this.dirty = false;
    }
  }
}
