import { computed, createApp, onMounted, ref, shallowRef } from 'vue';
import { render } from './.generated/template.js';
import { createPlot, faultTypes } from './view.js';

const api = window.magx;
createApp({
  render,
  setup() {
    const frame = shallowRef({ mode: 'idle' }), ports = ref([]), port = ref('');
    const pending = ref(false), error = ref('');
    const subtractBaseline = ref(true);
    const running = computed(() => ['baseline', 'live'].includes(frame.value.mode));
    const busy = computed(() => running.value || frame.value.mode === 'connecting');
    const modeText = computed(() => ({ idle: '未连接', connecting: '等待数据', stopped: '已停止', error: '采样失败',
      baseline: `静态采样 ${Math.ceil(frame.value.remaining)} s`, live: '实时采样' })[frame.value.mode]);
    const diagnostics = computed(() => !frame.value.diagnostics ? [] : faultTypes.map(([key, label, color]) => {
      const { current, counts } = frame.value.diagnostics[key];
      return { key, label, color, current, counts: Object.entries(counts).map(([id, n]) => `${id} ×${n}`).join('、') };
    }));
    const currentFaults = computed(() => diagnostics.value.filter(d => d.current.length));
    const badCount = computed(() => new Set(currentFaults.value.flatMap(d => d.current)).size);
    let plot, revision = 0;

    async function refresh() {
      try {
        ports.value = await api.ports();
        if (!ports.value.some(p => p.path === port.value)) port.value = ports.value[0]?.path ?? '';
        error.value = '';
      } catch (e) { error.value = e.message; }
    }
    async function update() {
      if (!pending.value) {
        const requested = revision;
        try {
          const next = await api.frame(subtractBaseline.value);
          if (revision !== requested) return;
          const old = frame.value;
          frame.value = next;
          if (busy.value && next.port) port.value = next.port;
          if (next.magnitude && (old.slot !== next.slot || old.corrected !== next.corrected)) plot.draw(next);
          else if (next.mode === 'connecting') plot.clear();
        } catch (e) { if (revision === requested) error.value = e.message; }
        finally { setTimeout(update, 120); }
      } else {
        setTimeout(update, 120);
      }
    }
    async function command(name) {
      pending.value = true;
      revision++;
      error.value = '';
      try {
        await api[name](port.value);
        if (name !== 'stop') { plot.clear(); frame.value = { mode: 'connecting' }; }
      } catch (e) { error.value = e.message.replace(/^Error invoking remote method '[^']+': (Error: )?/, ''); }
      finally { pending.value = false; }
    }
    onMounted(() => { plot = createPlot(); refresh(); update(); });
    return { frame, port, ports, pending, error, subtractBaseline, running, busy, modeText, diagnostics, currentFaults, badCount, refresh, command,
      reset: () => plot.reset(), icon: name => `./node_modules/lucide-static/icons/${name}.svg` };
  },
}).mount('#app');
