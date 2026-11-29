import { SerialPort } from 'serialport';
import { setTimeout as wait } from 'node:timers/promises';
import { baselineUs, points, ids, faultKeys, Decoder } from './protocol.js';
import { surfaceMagnitude } from './surface.js';
import { dipoleField } from './dipole-field.js';
import { probeXY } from './probe-layout.js';

const io = (port, method, ...args) => new Promise((resolve, reject) => {
  port[method](...args, err => err ? reject(err) : resolve());
});
const median = values => {
  values.sort((a, b) => a - b);
  return (values[Math.floor((values.length - 1) / 2)] + values[Math.floor(values.length / 2)]) / 2;
};

export class Capture {
  state = { mode: 'idle' };
  queue = Promise.resolve();

  constructor(demo = false) { this.demo = demo; }

  async ports() {
    return this.demo ? [{ path: 'DEMO', manufacturer: '模拟数据' }] : SerialPort.list();
  }

  command(name, port) {
    const task = this.queue.then(async () => {
      if (name === 'start') {
        if (this.run) throw Error('已在采样，请先停止。');
        if (!(await this.ports()).some(p => p.path === port)) throw Error('请选择可用串口。');
        await this.start(port);
      } else if (name === 'stop') {
        await this.stop();
      } else if (name === 'rebaseline') {
        const activePort = this.run?.port;
        if (!activePort) throw Error('当前未在采样。');
        await this.stop();
        await this.start(activePort);
      }
    });
    this.queue = task.catch(() => {});
    return task;
  }

  async start(port) {
    this.previous = null;
    const run = this.run = { port, decoder: new Decoder(), lastSlot: null, gaps: 0, times: [], samples: [],
      counts: faultKeys.map(() => new Uint32Array(points)), lastSeen: performance.now() };
    this.state = { mode: 'connecting', port };
    if (this.demo) {
      const began = performance.now();
      run.timer = setInterval(() => {
        const last = Math.floor((performance.now() - began) * 1000 / 6667);
        for (let slot = (run.lastSlot ?? -1) + 1; slot <= last && this.run === run; slot++) {
          const elapsed = slot * 6667, phase = Number(elapsed >= baselineUs);
          const faults = Array(points).fill(0);
          if (phase) { faults[0] = 2; faults[15] = 8; faults[38] = 4; }
          const demoModel = { position: [-24 - 10 * Math.sin((elapsed - baselineUs) / 2e6), 15, 20],
            moment: [80_000, -140_000, 390_000] };
          const vectors = faults.map((fault, i) => {
            if (fault) return null;
            const background = [50, -24, 31];
            return phase ? dipoleField([...probeXY(i), 0], demoModel).map((v, axis) => v + background[axis]) : background;
          });
          this.accept(run, { slot, elapsed, phase, online: points, faults, vectors, protocol: 'MXF2' });
        }
      }, 7);
      return;
    }
    try {
      const stream = run.stream = new SerialPort({ path: port, baudRate: 115200, autoOpen: false });
      stream.on('error', err => this.fail(run, err.message));
      stream.on('close', () => this.fail(run, '串口已断开。'));
      await io(stream, 'open');
      await io(stream, 'write', 'X');
      await io(stream, 'drain');
      await wait(150);
      await io(stream, 'flush');
      stream.on('data', chunk => {
        if (this.run !== run || run.failed) return;
        for (const frame of run.decoder.feed(chunk)) {
          if (this.run !== run || run.failed) break;
          this.accept(run, frame);
        }
      });
      await io(stream, 'write', 'S');
      run.timer = setInterval(() => {
        if (performance.now() - run.lastSeen > 4000) this.fail(run, '未收到 MAGX 数据，请检查串口和 C++ 固件。');
      }, 500);
    } catch (err) {
      await this.close(run);
      this.state = { mode: 'error', port, error: err.message };
      throw err;
    }
  }

  accept(run, { slot, elapsed, phase, online, faults, vectors, protocol }) {
    if (run.lastSlot === null && (phase || elapsed >= 500_000)) return;
    if (run.lastSlot !== null) {
      if (slot <= run.lastSlot) return;
      run.gaps += slot - run.lastSlot - 1;
    }
    run.lastSlot = slot;
    run.lastSeen = performance.now();
    run.times.push(elapsed);
    if (run.times.length > 150) run.times.shift();
    const rawVectors = vectors, rawFaults = faults;
    if (!phase) {
      if (run.samples.length < 4000) run.samples.push(vectors);
    } else {
      if (!run.offsets) {
        run.offsets = ids.map((_, i) => {
          const samples = run.samples.flatMap(frame => frame[i] ? [frame[i]] : []);
          return samples.length < 10 ? null : [0, 1, 2].map(axis => median(samples.map(v => v[axis])));
        });
        run.samples = [];
      }
      vectors = vectors.map((v, i) => {
        if (!v) return null;
        if (run.offsets[i]) return v.map((x, axis) => x - run.offsets[i][axis]);
        if (faults === rawFaults) faults = rawFaults.slice();
        faults[i] |= 32;
        return null;
      });
    }
    for (let i = 0; i < points; i++) {
      if (faults[i]) faultKeys.forEach((_, bit) => { if (faults[i] & (1 << bit)) run.counts[bit][i]++; });
    }
    const span = elapsed - run.times[0];
    run.latest = { phase, vectors, faults, rawVectors, rawFaults };
    this.state = { mode: phase ? 'live' : 'baseline', port: run.port, slot, online, protocol,
      remaining: Math.max(0, (baselineUs - elapsed) / 1e6),
      gaps: run.gaps, hz: span > 0 ? (run.times.length - 1) * 1e6 / span : 0 };
    if (!online) this.fail(run, '固件未配置任何探头，请检查阵列。');
  }

  snapshot(subtractBaseline = true) {
    const run = this.run ?? this.previous;
    if (!run?.latest) return this.state;
    const source = run.latest;
    const corrected = Boolean(source.phase && subtractBaseline);
    if (run.display?.source !== source || run.display.data.corrected !== corrected) {
      const vectors = corrected ? source.vectors : source.rawVectors;
      const faults = corrected ? source.faults : source.rawFaults;
      const diagnostics = Object.fromEntries(faultKeys.map((key, bit) => [key, {
        current: ids.filter((_, i) => faults[i] & (1 << bit)),
        counts: !corrected && key === 'baseline' ? {} :
          Object.fromEntries(ids.flatMap((id, i) => run.counts[bit][i] ? [[id, run.counts[bit][i]]] : [])),
      }]));
      run.display = { source, data: { corrected, valid: vectors.filter(Boolean).length,
        vectors, magnitude: surfaceMagnitude(vectors), diagnostics } };
    }
    return { ...this.state, ...run.display.data };
  }

  async close(run) {
    if (!run || this.run !== run) return;
    this.run = null;
    this.previous = run;
    clearInterval(run.timer);
    if (run.stream?.isOpen) {
      try { await io(run.stream, 'write', 'X'); await io(run.stream, 'drain'); } catch {}
      if (run.stream.isOpen) await io(run.stream, 'close').catch(() => {});
    }
  }

  fail(run, error) {
    if (this.run !== run || run.failed) return;
    run.failed = true;
    // Serialize unplug/timeout cleanup with the user controls so COM is released before reopening.
    this.queue = this.queue.then(async () => {
      if (this.run !== run) return;
      this.state = { ...this.state, mode: 'error', error };
      await this.close(run);
    }).catch(() => {});
  }

  async stop() {
    await this.close(this.run);
    this.state = { ...this.state, mode: 'stopped', error: undefined };
  }
}
