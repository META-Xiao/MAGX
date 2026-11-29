import * as THREE from 'three';
import { OrbitControls } from './node_modules/three/examples/jsm/controls/OrbitControls.js';
import { layout, probeXY, surfaceGrid } from './probe-layout.js';
import { createFieldArrows } from './field-arrows.js';

export const faultTypes = [
  ['status_read', '状态读取失败', '#ff6666'],
  ['xyz_read', 'XYZ 读取失败', '#ff6666'],
  ['overflow', '超量程', '#ffe354'],
  ['not_ready', '无新数据', '#77c8ff'],
  ['unconfigured', '探头未配置', '#d6afff'],
  ['baseline', '静态基线不足', '#b4eadb'],
  ['unknown', '原因未知', '#f4f4f4'],
];

export function createPlot() {
  const $ = (id) => document.getElementById(id);
  const plot = $('plot');
  const { cols, rows, pitch } = layout;
  const width = (cols - 1) * pitch, height = (rows - 1) * pitch;
  const scene = new THREE.Scene();
  scene.background = new THREE.Color('#151d1a');
  const camera = new THREE.OrthographicCamera(-44, 44, 37, -37, 0.1, 600);
  camera.up.set(0, 0, 1);
  camera.position.set(-width / 2, height / 2 + 62, 90);
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });
  const pixelRatio = Math.min(devicePixelRatio, 2);
  renderer.setPixelRatio(pixelRatio);
  renderer.domElement.setAttribute('aria-label', '3D 磁场画布');
  plot.append(renderer.domElement);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.minZoom = 0.25;
  controls.maxZoom = 3;
  controls.maxPolarAngle = Math.PI * 0.42;
  // Set the saved pose after OrbitControls has its board-centered target.
  controls.target.set(-width / 2, height / 2, 0);
  camera.position.set(-width / 2, height / 2 + 62, 90);
  controls.update();
  controls.saveState();
  const origins = Array.from({ length: rows * cols }, (_, i) => new THREE.Vector3(...probeXY(i), 0.22));
  const arrows = createFieldArrows(plot, origins);
  controls.addEventListener('change', arrows.invalidate);
  new ResizeObserver(() => {
    const w = plot.clientWidth, h = plot.clientHeight;
    if (!w || !h) return;
    const aspect = w / h, halfH = Math.max(27, 41 / aspect);
    camera.top = halfH; camera.bottom = -halfH;
    camera.left = -halfH * aspect; camera.right = halfH * aspect;
    camera.updateProjectionMatrix();
    renderer.setSize(w, h, false);
    arrows.resize(w, h, pixelRatio);
  }).observe(plot);

  const grid = new THREE.GridHelper(72, 12, 0x83958c, 0x364a41);
  grid.rotation.x = Math.PI / 2;
  grid.position.set(-width / 2, height / 2, -0.5);
  scene.add(grid);
  const basis = new THREE.AxesHelper(7);
  basis.setColors(new THREE.Color('#e34b4b'), new THREE.Color('#32be7f'), new THREE.Color('#629af5'));
  basis.position.set(pitch + 2, -pitch - 2, 0);
  scene.add(basis);

  const { cols: nx, rows: ny, subdivisions } = surfaceGrid;
  const positions = new Float32Array(nx * ny * 3);
  const colors = new Float32Array(positions.length);
  const indices = new Uint16Array((nx - 1) * (ny - 1) * 6);
  for (let j = 0; j < ny; j++) {
    for (let i = 0; i < nx; i++) {
      const a = j * nx + i;
      // PCB front: U5 is the origin; increasing column goes toward -X, increasing row toward +Y.
      positions.set([-i * pitch / subdivisions, j * pitch / subdivisions, 0], a * 3);
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  geometry.setAttribute('color', new THREE.BufferAttribute(colors, 3).setUsage(THREE.DynamicDrawUsage));
  geometry.setIndex(new THREE.BufferAttribute(indices, 1).setUsage(THREE.DynamicDrawUsage));
  geometry.setDrawRange(0, 0);
  const missingColor = '#808080';
  const surface = new THREE.Mesh(geometry, [
    new THREE.MeshBasicMaterial({vertexColors: true, side: THREE.DoubleSide}),
    new THREE.MeshBasicMaterial({color: missingColor, side: THREE.DoubleSide}),
  ]);
  scene.add(surface);
  const points = new THREE.Points(
    new THREE.BufferGeometry().setFromPoints(origins),
    new THREE.PointsMaterial({ color: 0x99b0a3, size: 0.62 })
  );
  scene.add(points);
  const tags = new Map(origins.map((position, i) => {
    const id = `U${[5, 14, 23, 32, 41, 51][Math.floor(i / cols)] + i % cols}`;
    const el = document.createElement('span');
    el.className = 'fault-tag';
    el.hidden = true;
    el.textContent = id;
    $('fault-tags').append(el);
    return [id, { el, position }];
  }));
  const projected = new THREE.Vector3();
  let activeTags = [];
  function updateTags(diagnostics) {
    for (const { el } of activeTags) el.hidden = true;
    activeTags = [];
    if (!diagnostics) return;
    const current = new Set();
    for (const [key, , color] of faultTypes) {
      for (const id of diagnostics[key].current) {
        const tag = tags.get(id);
        if (!tag || current.has(id)) continue;
        current.add(id);
        tag.el.style.setProperty('--fault-color', color);
        activeTags.push(tag);
      }
    }
  }
  function placeFaultTags() {
    if (!activeTags.length) return;
    const w = plot.clientWidth, h = plot.clientHeight;
    for (const { el, position } of activeTags) {
      projected.copy(position).project(camera);
      el.hidden = Math.abs(projected.x) > 1 || Math.abs(projected.y) > 1 || Math.abs(projected.z) > 1;
      if (el.hidden) continue;
      const x = (projected.x + 1) * w / 2, y = (1 - projected.y) * h / 2;
      el.style.transform = `translate(${x}px, ${y}px) translate(-50%, -50%)`;
    }
  }
  const palette = ['#172454', '#315f9e', '#26a497', '#f4e455', '#f28b36', '#df2020'];
  const stops = palette.map(c => new THREE.Color(c));
  const ramp = document.querySelector('.ramp');
  const ticks = [...document.querySelectorAll('.scale-tick')];
  const gradient = `linear-gradient(90deg, ${palette.join(', ')})`;
  const color = new THREE.Color();

  function updateScale(min, max) {
    const hasData = Number.isFinite(min);
    const span = hasData ? max - min : 0;
    // A uniform field can still contain tiny RBF round-off differences.
    const ranged = span >= 1e-6;
    const last = ticks.length - 1;
    const digits = ranged ? Math.min(8, Math.max(1, Math.ceil(-Math.log10(span / last)) + 1)) : 1;
    ramp.style.background = ranged ? gradient : hasData ? palette[0] : missingColor;
    ticks.forEach((tick, i) => {
      tick.hidden = !hasData || (!ranged && i !== last / 2);
      if (!tick.hidden) tick.textContent = Number((min + span * (i / last)).toFixed(digits));
    });
    return ranged ? span : 0;
  }

  function draw(frame) {
    if (!frame.magnitude) return;
    updateTags(frame.diagnostics);
    $('field-label').textContent = frame.corrected ? '|ΔB| · µT' : '|B| · µT';
    let count = 0, missing = indices.length, min = Infinity, max = -Infinity;
    const values = frame.magnitude;
    for (let j = 0; j < ny - 1; j++) {
      for (let i = 0; i < nx - 1; i++) {
        const a = j * nx + i, b = a + 1, c = a + nx, d = c + 1;
        const cell = [a, c, b, b, c, d];
        const corners = [values[a], values[b], values[c], values[d]];
        if (!corners.every(Number.isFinite)) {
          indices.set(cell, missing -= 6);
        } else {
          indices.set(cell, count);
          count += 6;
          min = Math.min(min, ...corners);
          max = Math.max(max, ...corners);
        }
      }
    }
    const span = updateScale(min, max);
    values.forEach((val, i) => {
      const t = span && Number.isFinite(val) ? Math.min(Math.max((val - min) / span, 0), 1) * (stops.length - 1) : 0;
      const k = Math.min(Math.floor(t), stops.length - 2);
      color.copy(stops[k]).lerp(stops[k + 1], t - k).toArray(colors, i * 3);
    });
    geometry.index.needsUpdate = geometry.attributes.color.needsUpdate = true;
    geometry.clearGroups();
    if (count) geometry.addGroup(0, count, 0);
    if (missing < indices.length) geometry.addGroup(missing, indices.length - missing, 1);
    geometry.setDrawRange(0, indices.length);
    arrows.setVectors(frame.vectors, frame.corrected);
  }
  function clear() {
    updateTags(null);
    geometry.setDrawRange(0, 0);
    arrows.setVectors([]);
    $('field-label').textContent = '|B| · µT';
    updateScale(Infinity, -Infinity);
  }
  clear();
  renderer.setAnimationLoop(() => {
    controls.update();
    renderer.render(scene, camera);
    arrows.render(camera);
    placeFaultTags();
  });
  return { draw, clear, reset: () => controls.reset() };
}
