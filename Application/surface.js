import { Matrix, LuDecomposition } from 'ml-matrix';
import { polygonHull, polygonArea } from 'd3-polygon';
import { layout, surfaceGrid } from './probe-layout.js';

const { cols, rows } = layout;
const { subdivisions, cols: surfaceCols, rows: surfaceRows } = surfaceGrid;
const coords = Array.from({ length: cols * rows }, (_, i) => [i % cols, Math.floor(i / cols)]);
const grid = Array.from({ length: surfaceCols * surfaceRows }, (_, i) =>
  [(i % surfaceCols) / subdivisions, Math.floor(i / surfaceCols) / subdivisions]);
const roundEven = n => n % 2 === 0.5 ? Math.floor(n) : Math.round(n);
const nearest = grid.map(([x, y]) => roundEven(x) + cols * roundEven(y));
const kernel = ([x, y], [a, b]) => {
  const r2 = (x - a) ** 2 + (y - b) ** 2;
  return r2 ? 0.5 * r2 * Math.log(r2) : 0;
};
const cache = new Map();

function fit(valid) {
  if (valid.length < 3) return null;
  const xy = valid.map(i => coords[i]);
  const hull = polygonHull(xy);
  if (!hull || Math.abs(polygonArea(hull)) < 1e-9) return null;
  const n = xy.length;
  const lhs = Matrix.zeros(n + 3, n + 3);
  xy.forEach((p, i) => {
    xy.forEach((q, j) => lhs.set(i, j, kernel(p, q)));
    [1, ...p].forEach((v, j) => { lhs.set(i, n + j, v); lhs.set(n + j, i, v); });
  });
  const present = new Set(valid);
  const inside = ([x, y]) => {
    const cross = hull.map(([a, b], i) => {
      const [c, d] = hull[(i + 1) % hull.length];
      return (c - a) * (y - b) - (d - b) * (x - a);
    });
    return cross.every(v => v >= -1e-9) || cross.every(v => v <= 1e-9);
  };
  const cells = grid.flatMap((p, i) => present.has(nearest[i]) && inside(p) ? [i] : []);
  return { solve: new LuDecomposition(lhs), cells, basis: new Matrix(cells.map(i => [...xy.map(q => kernel(grid[i], q)), 1, ...grid[i]])) };
}

export function surfaceMagnitude(vectors) {
  const valid = vectors.flatMap((v, i) => v ? [i] : []);
  const key = valid.join(',');
  if (!cache.has(key)) {
    if (cache.size >= 16) cache.delete(cache.keys().next().value);
    cache.set(key, fit(valid));
  }
  const result = Array(grid.length).fill(null);
  const model = cache.get(key);
  if (model) {
    const rhs = new Matrix([...valid.map(i => vectors[i]), [0, 0, 0], [0, 0, 0], [0, 0, 0]]);
    const values = model.basis.mmul(model.solve.solve(rhs));
    model.cells.forEach((cell, i) => { result[cell] = Math.hypot(...values.getRow(i)); });
  }
  return result;
}
