import assert from 'node:assert/strict';
import test from 'node:test';
import { crc32 } from 'node:zlib';
import { Capture } from './capture.js';
import { baselineUs, Decoder, points } from './protocol.js';
import { layout, surfaceGrid } from './probe-layout.js';
import { surfaceMagnitude } from './surface.js';
import { arrowLength } from './arrow-scale.js';

test('field arrows use a fixed magnitude scale and stay within the probe pitch', () => {
  assert.equal(arrowLength(0), 0);
  assert.equal(arrowLength(50), 2.7);
  assert(arrowLength(20) < arrowLength(50));
  assert(arrowLength(50) < arrowLength(200));
  assert(arrowLength(200) < arrowLength(1000));
  assert(arrowLength(1e6) < layout.pitch);
});

function packet(slot, elapsed, { legacy = false, baselineFault = false, liveFault = false } = {}) {
  const start = legacy ? 26 : 68, end = start + points * 6;
  const b = Buffer.alloc(end + 4);
  b.write(legacy ? 'MXF1' : 'MXF2');
  b.writeUInt32LE(slot, 4);
  b.writeUInt32LE(elapsed, 8);
  b[12] = Number(elapsed >= baselineUs);
  b[13] = points;
  if (legacy) {
    for (let i = 0; i < 6; i++) b.writeUInt16LE(i ? 0x1ff : 0x1fe, 14 + i * 2);
  }
  if (baselineFault) b[15] = 2;
  if (liveFault) { b[59] = 8 | 16; b[60] = 4; b[61] = 1; }
  for (let i = 0; i < points; i++) {
    b.writeInt16LE(elapsed >= baselineUs ? -50 : -100, start + i * 6);
    b.writeInt16LE(200, start + i * 6 + 2);
    b.writeInt16LE(-300, start + i * 6 + 4);
  }
  b.writeUInt32LE(crc32(b.subarray(0, end)), end);
  return b;
}

test('recover from a bad CRC and decode split MXF2 and MXF1 packets', () => {
  const next = packet(7, 42_000, { liveFault: true });
  const corrupt = Buffer.from(next);
  corrupt[395] ^= 1;
  const decoder = new Decoder();
  assert.deepEqual([...decoder.feed(Buffer.concat([Buffer.from('noiseMXF9'), corrupt, next.subarray(0, 3)]))], []);
  const [recent, old] = [...decoder.feed(Buffer.concat([next.subarray(3), packet(8, 48_000, { legacy: true })]))];
  assert.equal(recent.protocol, 'MXF2');
  assert.equal(recent.slot, 7);
  assert.equal(recent.elapsed, 42_000);
  assert.deepEqual(recent.vectors[0], [-10, 20, -30]);
  assert.equal(recent.vectors[45], null);
  assert.equal(recent.faults[45], 24);
  assert.equal(old.protocol, 'MXF1');
  assert.equal(old.vectors[0], null);
  assert.equal(old.faults[0], 64);
  assert.equal(old.faults.filter(Boolean).length, 1);
});

test('subtract the baseline, count overlapping faults and reset on rebaseline', async t => {
  const capture = new Capture(true);
  t.after(() => capture.command('stop'));
  await capture.command('start', 'DEMO');
  const run = capture.run;
  clearInterval(run.timer);
  for (let i = 0; i < 10; i++) {
    for (const frame of run.decoder.feed(packet(i, i * 6667, { baselineFault: true }))) capture.accept(run, frame);
  }
  for (const frame of run.decoder.feed(packet(12, baselineUs, { liveFault: true }))) capture.accept(run, frame);
  const live = capture.snapshot();
  assert.equal(live.mode, 'live');
  assert.equal('model' in live, false);
  assert.equal(live.gaps, 2);
  assert.equal(live.valid, 50);
  assert.deepEqual(live.vectors[0], [5, 0, 0]);
  assert.equal(live.vectors[45], null);
  assert.deepEqual(live.diagnostics.status_read, { current: [], counts: { U6: 10 } });
  for (const [key, id] of Object.entries({ baseline: 'U6', overflow: 'U51', xyz_read: 'U51', not_ready: 'U52', unconfigured: 'U53' })) {
    assert.deepEqual(live.diagnostics[key], { current: [id], counts: { [id]: 1 } });
  }
  const raw = capture.snapshot(false);
  assert.equal(raw.slot, live.slot);
  assert.equal(raw.corrected, false);
  assert.equal(raw.valid, 51);
  assert.deepEqual(raw.vectors[0], [-5, 20, -30]);
  assert.deepEqual(raw.vectors[1], raw.vectors[0]);
  assert.equal(raw.vectors[45], null);
  assert.deepEqual(raw.diagnostics.overflow, live.diagnostics.overflow);
  assert.deepEqual(raw.diagnostics.baseline, { current: [], counts: {} });
  assert.deepEqual(capture.snapshot(true), live);
  await capture.command('rebaseline');
  assert.notEqual(capture.run, run);
  assert.deepEqual(capture.snapshot(), { mode: 'connecting', port: 'DEMO' });
  assert.equal(capture.run.counts.flatMap(v => Array.from(v)).some(Boolean), false);
  await capture.command('stop');
  assert.equal(capture.snapshot().mode, 'stopped');
});

test('surface ends at the outermost probes and does not fill invalid probes', () => {
  const { cols, rows, subdivisions } = surfaceGrid;
  const at = (x, y) => x + y * cols;
  const vectors = Array(points).fill([3, 4, 0]);
  const all = surfaceMagnitude(vectors);
  assert.equal(cols, 33);
  assert.equal(rows, 21);
  assert.equal(all.length, cols * rows);
  assert(all.every(value => Math.abs(value - 5) < 1e-8));
  vectors[0] = vectors[13] = null;
  const masked = surfaceMagnitude(vectors);
  assert.equal(masked[0], null);
  assert.equal(masked[at(4 * subdivisions, subdivisions)], null);
  assert(Math.abs(masked[at(cols - 1, 0)] - 5) < 1e-8);
  assert(surfaceMagnitude(Array(points).fill(null)).every(value => value === null));

  const gradient = surfaceMagnitude(vectors.map((_, i) => [10 + i % layout.cols + 2 * Math.floor(i / layout.cols), 0, 0]));
  for (let y = 0; y < rows; y++) {
    for (let x = 0; x < cols; x++) {
      const expected = 10 + (x + 2 * y) / subdivisions;
      assert(Math.abs(gradient[at(x, y)] - expected) < 1e-8);
    }
  }
});
