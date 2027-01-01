// Runs the browser scenarios against one running backend and appends one JSON line per scenario.
//   node web/drive.mjs <backend> <api url> <page url> <round> <out.jsonl> [quick]
import { execSync } from 'node:child_process';
import { appendFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

const playwrightAt = process.env.PLAYWRIGHT_MODULE
  ?? join(execSync('npm root -g', { encoding: 'utf8' }).trim(), 'playwright', 'index.mjs');
const { chromium } = await import(resolve(playwrightAt));
const [backend, api, pageUrl, round, out, quick] = process.argv.slice(2);

const browser = await chromium.launch({
  channel: 'chromium', headless: process.env.BENCH_HEADED !== '1',
  args: ['--use-angle=metal', '--enable-gpu', '--ignore-gpu-blocklist', '--enable-precise-memory-info',
    '--disable-background-timer-throttling', '--disable-renderer-backgrounding'],
});

const fast = quick === 'quick';
const n = (full, small) => (fast ? small : full);
/** [name, arguments] per format/implementation pair. */
const plan = [
  ...['single', 'block24', 'block168', 'prefetch'].map((strategy) => ['hours', { strategy, steps: n(48, 12) }]),
  ['hours', { strategy: 'single', steps: n(16, 4), view: 'overview', mode: 'viewport' }],
  ['hours', { strategy: 'single', steps: n(16, 4), view: 'overview', mode: 'all' }],
  ['jumps', { steps: n(40, 8) }],
  ['jumps', { steps: n(16, 4), view: 'overview', mode: 'all' }],
  ['metrics', { steps: n(32, 8) }],
  ['metrics', { steps: n(16, 4), view: 'overview', mode: 'all' }],
  ['allMetrics', { steps: n(10, 3) }],
  ['filters', { steps: n(20, 5) }],
  ...[2, 10, 30].flatMap((rate) => ['single', 'block24', 'prefetch'].map((strategy) => ['playback', { rate, strategy, seconds: n(10, 3) }])),
  ['playback', { rate: 10, strategy: 'block24', seconds: n(10, 3), view: 'overview', mode: 'all' }],
  ['hover', { count: n(120, 20) }],
  ['select', { count: n(20, 4) }],
  ...['overview', 'detail'].map((view) => ['zoomPan', { view, frames: n(180, 45) }]),
  ['zoomPan', { view: 'overview', mode: 'all', frames: n(90, 30) }],
  ...['single', 'block24'].map((strategy) => ['combined', { strategy, seconds: n(30, 8), rate: 4 }]),
  ['combined', { strategy: 'single', seconds: n(30, 8), rate: 4, view: 'overview', mode: 'all' }],
];
const encodings = [['binary', 'columnar'], ['json', 'columnar'], ['json', 'rows'], ['binary', 'rows']];
/** The encodings other than binary/columnar are compared on the data-heavy actions. */
const reduced = new Set(['load', 'hours', 'jumps', 'allMetrics', 'select', 'playback', 'combined']);

for (const [index, [format, impl]] of (fast ? encodings.slice(0, 2) : encodings).entries()) {
  const context = await browser.newContext({ viewport: { width: 1600, height: 1000 }, deviceScaleFactor: 1 });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  const client = await context.newCDPSession(page);
  await client.send('Performance.enable');
  const heap = async () => {
    const { metrics } = await client.send('Performance.getMetrics');
    const get = (name) => metrics.find((m) => m.name === name)?.value;
    return { heapMb: get('JSHeapUsedSize') / 2 ** 20, nodes: get('Nodes'), layoutS: get('LayoutDuration'), styleS: get('RecalcStyleDuration'), scriptS: get('ScriptDuration'), taskS: get('TaskDuration') };
  };
  const run = async (name, options) => {
    const before = await heap();
    const result = await page.evaluate(([scenario, args]) => window.bench[scenario](args), [name, options]);
    const after = await heap();
    appendFileSync(out, `${JSON.stringify({ backend, round: Number(round), format, impl, scenario: name, options, result, browser: { before, after }, errors })}\n`);
    if (errors.length) throw new Error(errors.join('; '));
  };
  const open = async () => {
    await page.goto(`${pageUrl}?api=${encodeURIComponent(api)}&format=${format}&impl=${impl}`);
    await page.waitForFunction(() => Boolean(window.bench), null, { timeout: 60000 });
  };
  // First load of the complete map, several times on a fresh page.
  for (let k = 0; k < (fast || index > 0 ? 2 : 4); k++) { await open(); await run('load', {}); }
  if (index === 0) {
    const info = await page.evaluate(() => {
      const gl = document.createElement('canvas').getContext('webgl');
      const extension = gl?.getExtension('WEBGL_debug_renderer_info');
      return { userAgent: navigator.userAgent, cores: navigator.hardwareConcurrency, renderer: extension ? gl.getParameter(extension.UNMASKED_RENDERER_WEBGL) : null };
    });
    appendFileSync(out, `${JSON.stringify({ backend, round: Number(round), scenario: 'browser', result: info })}\n`);
  }
  for (const [name, options] of plan) {
    if (index > 0 && (!reduced.has(name) || options.view === 'overview')) continue;
    if (index > 1 && !['hours', 'allMetrics', 'select'].includes(name)) continue;
    await run(name, options);
    process.stdout.write(`${backend} ${format}/${impl} ${name} ${JSON.stringify(options)}\n`);
  }
  await context.close();
}
await browser.close();
