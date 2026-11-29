import { Vector3 } from 'three';
import { arrowLength } from './arrow-scale.js';

export function createFieldArrows(plot, origins) {
  const canvas = document.createElement('canvas');
  canvas.className = 'field-arrows';
  canvas.setAttribute('aria-hidden', 'true');
  plot.append(canvas);
  const ctx = canvas.getContext('2d');
  const tips = origins.map(() => new Vector3());
  const active = [];
  const start = new Vector3(), end = new Vector3();
  let width = 0, height = 0, dirty = true;

  function resize(w, h, pixelRatio) {
    width = w;
    height = h;
    canvas.width = Math.round(w * pixelRatio);
    canvas.height = Math.round(h * pixelRatio);
    ctx.setTransform(canvas.width / w, 0, 0, canvas.height / h, 0, 0);
    ctx.lineCap = ctx.lineJoin = 'round';
    dirty = true;
  }

  function setVectors(vectors, corrected) {
    active.length = 0;
    const floor = corrected ? 10 : 0.01;
    vectors.forEach((vector, i) => {
      if (!vector) return;
      const tip = tips[i].fromArray(vector);
      const magnitude = tip.length();
      if (!Number.isFinite(magnitude) || magnitude <= floor) return;
      tip.multiplyScalar(arrowLength(magnitude) / magnitude).add(origins[i]);
      active.push(i);
    });
    dirty = true;
  }

  function render(camera) {
    if (!dirty || !width || !height) return;
    dirty = false;
    ctx.clearRect(0, 0, width, height);
    ctx.beginPath();
    for (const i of active) {
      // Project both ends of the measured 3D vector; keep strokes and heads in screen pixels.
      start.copy(origins[i]).project(camera);
      end.copy(tips[i]).project(camera);
      const x = (1 + start.x) * width / 2, y = (1 - start.y) * height / 2;
      const tx = (1 + end.x) * width / 2, ty = (1 - end.y) * height / 2;
      const length = Math.hypot(tx - x, ty - y);
      if (length < 3) continue;
      const ux = (tx - x) / length, uy = (ty - y) / length;
      const head = Math.min(8, length * 0.42), wing = head * 0.55;
      const hx = tx - ux * head, hy = ty - uy * head;
      ctx.moveTo(x, y);
      ctx.lineTo(tx, ty);
      ctx.moveTo(hx - uy * wing, hy + ux * wing);
      ctx.lineTo(tx, ty);
      ctx.lineTo(hx + uy * wing, hy - ux * wing);
    }
    ctx.strokeStyle = 'rgba(12, 24, 29, 0.82)';
    ctx.lineWidth = 3.6;
    ctx.stroke();
    ctx.strokeStyle = '#eef9f6';
    ctx.lineWidth = 1.65;
    ctx.stroke();
  }

  return { resize, setVectors, render, invalidate: () => { dirty = true; } };
}
