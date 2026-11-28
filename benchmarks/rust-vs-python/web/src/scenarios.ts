// The user actions of benchmark B (network map) and C (combined dashboard). Driven by web/drive.mjs.
import { frame, load, painted, settings, type Timed } from './data';
import type { NetworkMap } from './map';
import type { Charts } from './main';

export interface Step {
  totalMs: number; // action until the new picture was painted
  requestMs: number; decodeMs: number; paintMs: number; bytes: number; serverMs: number; cached: boolean;
}

/** Frame intervals while a scenario runs. */
class Frames {
  private times: number[] = [];
  private running = true;
  private longTasks: number[] = [];
  private observer = new PerformanceObserver((list) => { for (const e of list.getEntries()) this.longTasks.push(e.duration); });
  constructor() {
    this.observer.observe({ entryTypes: ['longtask'] });
    const tick = (t: number) => { this.times.push(t); if (this.running) requestAnimationFrame(tick); };
    requestAnimationFrame(tick);
  }
  stop() {
    this.running = false;
    this.observer.disconnect();
    const gaps = this.times.slice(1).map((t, i) => t - this.times[i]).sort((a, b) => a - b);
    const seconds = (this.times[this.times.length - 1] - this.times[0]) / 1000;
    const at = (p: number) => gaps[Math.min(gaps.length - 1, Math.floor(p * gaps.length))] ?? 0;
    return {
      frames: gaps.length, seconds, fps: seconds ? gaps.length / seconds : 0, frameP50: at(0.5), frameP95: at(0.95),
      frameP99: at(0.99), frameMax: at(1),
      droppedFrames: gaps.reduce((n, g) => n + Math.max(0, Math.round(g / (1000 / 60)) - 1), 0),
      longTasks: this.longTasks.length, longTaskMs: this.longTasks.reduce((a, b) => a + b, 0),
    };
  }
}

/** The values of the hours, fetched one by one, in blocks, or ahead of the slider. */
class Source {
  private blocks = new Map<string, Promise<Timed>>();
  private ahead = new Map<string, Promise<Timed>>();
  bytes = 0;
  requests = 0;
  readonly strategy: string;
  readonly start: number;
  constructor(strategy: string, start: number) { this.strategy = strategy; this.start = start; }

  private fetch(path: string) {
    this.requests++;
    return load(path).then((found) => { this.bytes += found.bytes; return found; });
  }

  /** {answer, values of hour t, positions} and whether it was already there. */
  async hour(t: number, metric: string, filter = '') {
    const size = this.strategy === 'block24' ? 24 : this.strategy === 'block168' ? 168 : 0;
    if (size) {
      const first = this.start + Math.floor((t - this.start) / (size * 3600)) * size * 3600;
      const key = `${first}|${metric}|${filter}`;
      const cached = this.blocks.has(key);
      if (!cached) {
        if (this.blocks.size > 3) this.blocks.delete(this.blocks.keys().next().value!);
        this.blocks.set(key, this.fetch(`/map/block?t=${first}&hours=${size}&metric=${metric}${filter}`));
      }
      const answer = await this.blocks.get(key)!;
      const count = answer.meta.count as number;
      const offset = ((t - first) / 3600) * count;
      const column = answer.columns[metric];
      const values = column.subarray ? column.subarray(offset, offset + count) : column.slice(offset, offset + count);
      return { answer, values, positions: answer.columns.index, cached };
    }
    const path = (at: number) => `/map/hour?t=${at}&metric=${metric}${filter}`;
    const key = path(t);
    let pending = this.ahead.get(key);
    const cached = pending !== undefined;
    pending ??= this.fetch(key);
    this.ahead.delete(key);
    if (this.strategy === 'prefetch') {
      for (let k = 1; k <= 4; k++) {
        const next = path(t + k * 3600);
        if (!this.ahead.has(next)) this.ahead.set(next, this.fetch(next));
      }
    }
    const answer = await pending;
    return { answer, values: answer.columns[metric], positions: answer.columns.index, cached };
  }
}

async function step(map: NetworkMap, source: Source, t: number, metric: string, filter = ''): Promise<Step> {
  const started = performance.now();
  const { answer, values, positions, cached } = await source.hour(t, metric, filter);
  const ready = performance.now();
  map.setValues(metric, values, positions);
  const done = performance.now();
  await painted();
  return {
    totalMs: performance.now() - started, requestMs: cached ? ready - started : answer.requestMs,
    decodeMs: cached ? 0 : answer.decodeMs, paintMs: done - ready, bytes: cached ? 0 : answer.bytes,
    serverMs: cached ? 0 : answer.server.total, cached,
  };
}

export function scenarios(map: NetworkMap, charts: Charts, manifest: any) {
  const noon = manifest.start + (180 * 24) * 3600;
  const hour = (k: number) => manifest.start + (((k % manifest.hours) + manifest.hours) % manifest.hours) * 3600;
  const filters = Array.from({ length: 20 }, (_, k) =>
    k % 4 === 3 ? '' : `&grid=${manifest.grids[k % 5]}${k % 2 ? `&kv=${manifest.voltages[(k >> 1) % 4]}` : ''}`);

  return {
    async load() {
      const frames = new Frames();
      const started = performance.now();
      const timings = await map.load();
      await painted();
      const totalMs = performance.now() - started;
      return { ...timings, totalMs, frames: frames.stop() };
    },

    /** Continuous hour changes, one after the other, as fast as each picture appears. */
    async hours({ steps = 48, strategy = 'single', metric = 'P', view = 'detail', mode = 'viewport' }) {
      map.setMode(mode as 'viewport'); map.show(view as 'detail');
      const source = new Source(strategy, noon);
      const frames = new Frames();
      const result: Step[] = [];
      for (let k = 0; k < steps; k++) result.push(await step(map, source, noon + k * 3600, metric));
      return { steps: result, frames: frames.stop(), requests: source.requests, bytes: source.bytes };
    },

    /** Jumps to arbitrary hours of the year. */
    async jumps({ steps = 40, view = 'detail', mode = 'viewport' }) {
      map.setMode(mode as 'viewport'); map.show(view as 'detail');
      const source = new Source('single', noon);
      const frames = new Frames();
      const result: Step[] = [];
      for (let k = 0; k < steps; k++) result.push(await step(map, source, hour((k + 1) * 1_000_003), 'P'));
      return { steps: result, frames: frames.stop() };
    },

    /** Switching between the four measurements at one time. */
    async metrics({ steps = 32, view = 'detail', mode = 'viewport' }) {
      map.setMode(mode as 'viewport'); map.show(view as 'detail');
      const source = new Source('single', noon);
      const result: Step[] = [];
      for (let k = 0; k < steps; k++) result.push(await step(map, source, noon + Math.floor(k / 4) * 3600, 'PQIU'[(k + 1) % 4]));
      return { steps: result };
    },

    /** All 50,000 elements with all four measurements in one request. */
    async allMetrics({ steps = 10 }) {
      const result = [];
      for (let k = 0; k < steps; k++) {
        const found = await load(`/map/hour?t=${noon + k * 3600}&metric=all`);
        result.push({ requestMs: found.requestMs, decodeMs: found.decodeMs, bytes: found.bytes, serverMs: found.server.total,
          totalMs: found.requestMs + found.decodeMs });
      }
      return { steps: result };
    },

    /** Changing grid / voltage-level filters; elements outside are greyed. */
    async filters({ steps = 20, view = 'overview', mode = 'all' }) {
      map.setMode(mode as 'viewport'); map.show(view as 'detail');
      const source = new Source('single', noon);
      const result: Step[] = [];
      for (let k = 0; k < steps; k++) result.push(await step(map, source, noon, 'P', filters[k % filters.length]));
      return { steps: result };
    },

    /** Automatic playback at a target speed (hours per second) for a fixed time. */
    async playback({ rate = 5, seconds = 12, strategy = 'single', view = 'detail', mode = 'viewport' }) {
      map.setMode(mode as 'viewport'); map.show(view as 'detail');
      const source = new Source(strategy, noon);
      await step(map, source, noon, 'P');
      const frames = new Frames();
      const result: Step[] = [];
      const started = performance.now();
      let shown = 0;
      let late = 0;
      while (performance.now() - started < seconds * 1000) {
        const due = started + shown * (1000 / rate);
        while (performance.now() < due) await frame();
        if (performance.now() - due > 1000 / rate) late++;
        result.push(await step(map, source, noon + (++shown) * 3600, 'P'));
      }
      const elapsed = (performance.now() - started) / 1000;
      return { steps: result, frames: frames.stop(), targetRate: rate, achievedRate: shown / elapsed, lateSteps: late,
        requests: source.requests, bytes: source.bytes };
    },

    /** Pointer over equipment: lookup, tooltip with the value, outline. */
    async hover({ count = 120, view = 'detail' }) {
      map.setMode('viewport'); map.show(view as 'detail');
      const source = new Source('single', noon);
      await step(map, source, noon, 'P');
      const targets = [...map.viewport.visible].slice(0, 400);
      const tooltip = document.querySelector<HTMLElement>('.tooltip')!;
      const over = (event: Event) => {
        const i = map.indexAt(event.target);
        if (i === null) return;
        tooltip.textContent = `${map.index.figmaIds[i]} · P ${map.values?.[i]?.toFixed(2) ?? '—'} MW`;
        map.outline(i);
      };
      map.svg.addEventListener('pointerover', over);
      const result: number[] = [];
      const handler: number[] = [];
      for (let k = 0; k < count; k++) {
        const i = targets[(k * 37) % targets.length];
        const node = map.paints[i].all[0];
        const started = performance.now();
        node.dispatchEvent(new PointerEvent('pointerover', { bubbles: true }));
        handler.push(performance.now() - started);
        await painted();
        result.push(performance.now() - started);
      }
      map.svg.removeEventListener('pointerover', over);
      return { visible: targets.length, totalMs: result, handlerMs: handler };
    },

    /** Choosing equipment: its complete year (four measurements) as a chart. */
    async select({ count = 20 }) {
      const result = [];
      for (let k = 0; k < count; k++) {
        const i = (k * 2503 + 17) % map.index.elementIds.length;
        const started = performance.now();
        map.outline(i);
        const found = await load(`/series?element=${map.index.elementIds[i]}&metric=all`);
        const ready = performance.now();
        await charts.series(found);
        result.push({ requestMs: found.requestMs, decodeMs: found.decodeMs, bytes: found.bytes, serverMs: found.server.total,
          chartMs: performance.now() - ready, totalMs: performance.now() - started });
      }
      return { steps: result };
    },

    /** Zoom and pan: one camera step per frame, as a wheel or drag does. */
    async zoomPan({ view = 'overview', mode = 'viewport', frames: count = 180 }) {
      map.setMode(mode as 'viewport'); map.show(view as 'detail');
      const source = new Source('single', noon);
      await step(map, source, noon, 'P');
      await painted();
      const start = { ...map.view };
      const width = map.host.clientWidth, height = map.host.clientHeight;
      const frames = new Frames();
      const work: number[] = [];
      for (let k = 0; k < count; k++) {
        await frame();
        const began = performance.now();
        const third = Math.floor((3 * k) / count);
        if (third === 1) map.view = { ...map.view, x: map.view.x + 6, y: map.view.y + 3 }; // pan
        else {
          const factor = third === 0 ? 1.02 : 1 / 1.02; // zoom in, then out, around the centre
          const v = map.view, k2 = Math.min(40, Math.max(0.5, v.k * factor));
          map.view = { k: k2, x: width / 2 - ((width / 2 - v.x) * k2) / v.k, y: height / 2 - ((height / 2 - v.y) * k2) / v.k };
        }
        map.apply();
        work.push(performance.now() - began);
      }
      const measured = frames.stop();
      map.view = start;
      map.apply();
      return { view, mode, frames: measured, scriptMs: work };
    },

    /** C: the map plays, four custom charts reload on filter and measurement changes, equipment details load. */
    async combined({ seconds = 30, rate = 4, strategy = 'single', view = 'detail', mode = 'viewport' }) {
      map.setMode(mode as 'viewport'); map.show(view as 'detail');
      const source = new Source(strategy, noon);
      await step(map, source, noon, 'P');
      const frames = new Frames();
      const steps: Step[] = [];
      const chartRounds: { totalMs: number; requestMs: number[]; bytes: number }[] = [];
      const details: number[] = [];
      let metric = 'P';
      let filter = '';
      const started = performance.now();
      const alive = () => performance.now() - started < seconds * 1000;
      const wait = (ms: number) => new Promise((done) => setTimeout(done, ms));
      const playing = (async () => {
        for (let k = 1; alive(); k++) {
          const due = started + k * (1000 / rate);
          while (performance.now() < due) await frame();
          steps.push(await step(map, source, noon + k * 3600, metric, filter));
        }
      })();
      const controls = (async () => {
        for (let k = 1; alive(); k++) {
          await wait(3000);
          if (k % 2) metric = 'PQIU'[((k + 1) / 2) % 4];
          else filter = filters[k % filters.length];
        }
      })();
      const analytics = (async () => {
        for (let k = 0; alive(); k++) {
          const grid = manifest.grids[k % 5];
          const chosen = Array.from({ length: 50 }, (_, i) => map.index.elementIds[(k * 911 + i * 401) % map.index.elementIds.length]).join(',');
          const began = performance.now();
          const answers = await Promise.all([
            load(`/analytics/histogram?elements=${chosen}&metric=P`),
            load(`/analytics/kde?elements=${chosen}&metric=U`),
            load(`/analytics/aggregate?elements=${chosen}&metric=Q&bucket=day`),
            load(`/analytics/stats?grid=${grid}&metric=I&start=${noon + k * 3600}&end=${noon + (k + 23) * 3600}`),
          ]);
          await charts.analytics(answers);
          chartRounds.push({ totalMs: performance.now() - began, requestMs: answers.map((a) => a.requestMs),
            bytes: answers.reduce((n, a) => n + a.bytes, 0) });
          await wait(500);
        }
      })();
      const detail = (async () => {
        for (let k = 0; alive(); k++) {
          const began = performance.now();
          const found = await load(`/series?element=${map.index.elementIds[(k * 6007 + 3) % map.index.elementIds.length]}&metric=all`);
          await charts.series(found);
          details.push(performance.now() - began);
          await wait(1500);
        }
      })();
      await Promise.all([playing, controls, analytics, detail]);
      const elapsed = (performance.now() - started) / 1000;
      return { steps, frames: frames.stop(), targetRate: rate, achievedRate: steps.length / elapsed, chartRounds, detailMs: details,
        format: settings.format, impl: settings.impl };
    },
  };
}
