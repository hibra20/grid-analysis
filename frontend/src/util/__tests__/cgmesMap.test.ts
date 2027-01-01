import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createServer } from 'vite';
import { cgmesName, isCgmesFile } from '../map/cgmesFiles.ts';

test('the map is named after the file, or after what the names of the profiles have in common', () => {
  assert.equal(cgmesName(['IEEE39.zip']), 'IEEE39');
  assert.equal(cgmesName(['2027_Netz_EQ.xml', '2027_Netz_TP.xml']), '2027_Netz');
  assert.equal(cgmesName(['EQ.xml', 'TP.xml']), 'CGMES-Netz');
  assert.deepEqual(['a.XML', 'b.zip', 'c.svg'].map(isCgmesFile), [true, true, false]);
});

test('a network is drawn twice, every line, transformer and busbar as one object the server can link', async () => {
  const server = await createServer({ configFile: false, root: new URL('../../..', import.meta.url).pathname, server: { middlewareMode: true, hmr: false, ws: false }, logLevel: 'error', optimizeDeps: { noDiscovery: true } });
  try {
    const { drawNetwork } = await server.ssrLoadModule('/src/cgmes/draw.ts');
    const read = () => JSON.parse(readFileSync(new URL('./fixtures/cgmes-network.json', import.meta.url), 'utf8'));
    const network = read(), shares: number[] = [];
    const views = await drawNetwork(network, (share: number) => shares.push(share));
    assert.deepEqual(Object.keys(views), ['geo', 'plan']);
    for (const svg of Object.values(views) as string[]) {
      const drawn = new Set([...svg.matchAll(/<g id="_[\da-f-]{36}"[^>]* data-id="([^"]+)"/g)].map((m) => m[1]));
      for (const asset of network.assets) assert.ok(drawn.has(asset.id), `${asset.type} ${asset.id}`);
      // The star point of a three-winding transformer is part of its symbol, not a busbar.
      for (const station of network.stations) if (station.kind !== 'Transformer 3W') assert.ok(drawn.has(station.id), station.name);
      assert.ok(!svg.includes('data-legend') && /<g id="Legend"/.test(svg));
      assert.equal(svg.match(/<g[ >]/g)!.length, svg.match(/<\/g>/g)!.length + (svg.match(/<g [^>]*\/>/g)?.length ?? 0));
    }
    assert.ok(shares.length > 0 && shares.every((share) => share >= 0 && share <= 1));
    assert.deepEqual(Object.keys(await drawNetwork({ ...read(), geo: false })), ['plan']);
  } finally {
    await server.close();
  }
});
