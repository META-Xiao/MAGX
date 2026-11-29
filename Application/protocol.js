import { crc32 } from 'node:zlib';
import { layout } from './probe-layout.js';

export const { cols, rows } = layout;
export const points = cols * rows;
export const ids = [5, 14, 23, 32, 41, 51].flatMap(first => Array.from({ length: cols }, (_, j) => `U${first + j}`));
export const faultKeys = ['unconfigured', 'status_read', 'not_ready', 'overflow', 'xyz_read', 'baseline', 'unknown'];
export const baselineUs = 20_000_000;

export class Decoder {
  buffer = Buffer.alloc(0);

  *feed(chunk) {
    this.buffer = Buffer.concat([this.buffer, chunk]);
    while (this.buffer.length >= 4) {
      const start = this.buffer.indexOf('MXF');
      if (start < 0) { this.buffer = this.buffer.subarray(-3); return; }
      this.buffer = this.buffer.subarray(start);
      if (this.buffer.length < 4) return;
      const protocol = this.buffer.toString('ascii', 0, 4);
      const offset = { MXF1: 26, MXF2: 68 }[protocol];
      if (!offset) { this.buffer = this.buffer.subarray(1); continue; }
      const end = offset + points * 6;
      if (this.buffer.length < end + 4) return;
      const b = this.buffer;
      if (crc32(b.subarray(0, end)) !== b.readUInt32LE(end)) { this.buffer = b.subarray(1); continue; }
      this.buffer = b.subarray(end + 4);
      const phase = b[12], online = b[13];
      if (phase > 1 || online > points) continue;
      const faults = Array.from({ length: points }, (_, i) => protocol === 'MXF2' ? b[14 + i] :
        (b.readUInt16LE(14 + 2 * Math.floor(i / cols)) & (1 << (i % cols))) ? 0 : 64);
      const vectors = faults.map((fault, i) => fault ? null : [0, 2, 4].map(axis => b.readInt16LE(offset + 6 * i + axis) / 10));
      yield { protocol, slot: b.readUInt32LE(4), elapsed: b.readUInt32LE(8), phase, online, faults, vectors };
    }
  }
}
