import test from 'node:test';
import assert from 'node:assert/strict';
import { JSDOM } from 'jsdom';
import type { WindowLike } from 'dompurify';
import { sanitizeSvg } from '../sanitizeSvg.ts';
import { toCsv } from '../csv.ts';
import { escapeHtml } from '../across/acrossColors.ts';

test('SVG maps retain geometry, ids, gradients and fragment references', () => {
  const dom = new JSDOM();
  const svg = sanitizeSvg('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><defs><linearGradient id="paint"><stop offset="0" stop-color="red"/></linearGradient></defs><path id="equipment" d="M0 0L10 10" fill="url(#paint)"/></svg>', dom.window as unknown as WindowLike);
  assert.ok(svg);
  assert.equal(svg.querySelector('#equipment')?.getAttribute('fill'), 'url(#paint)');
  assert.ok(svg.querySelector('#paint'));
  assert.equal(svg.getAttribute('viewBox'), '0 0 10 10');
  dom.window.close();
});

test('SVG maps remove active content, CSS, external resources and alternate namespace links', () => {
  const dom = new JSDOM();
  const svg = sanitizeSvg(`<svg xmlns="http://www.w3.org/2000/svg" xmlns:k="http://www.w3.org/1999/xlink">
    <script>alert(1)</script><foreignObject><div>foreign</div></foreignObject>
    <style>@import url(https://example.invalid/leak); body{display:none}</style>
    <a><set attributeName="k:href" to="javascript:alert(1)"/><text>click</text></a>
    <animate attributeName="href" values="javascript:alert(1)"/>
    <path id="p" onload="alert(1)" style="fill:url(https://example.invalid/style)" fill="url(https://example.invalid/paint)"/>
    <image id="remote" k:href="https://example.invalid/image"/>
    <image id="embedded" href="data:image/svg+xml;base64,PHN2Zy8+"/>
    <image id="raster" href="data:image/png;base64,aGVsbG8="/>
  </svg>`, dom.window as unknown as WindowLike);
  assert.ok(svg);
  assert.equal(svg.querySelector('script,foreignObject,style,a,set,animate'), null);
  assert.equal(svg.querySelector('#p')?.getAttribute('onload'), null);
  assert.equal(svg.querySelector('#p')?.getAttribute('style'), null);
  assert.equal(svg.querySelector('#p')?.getAttribute('fill'), null);
  assert.equal(svg.querySelector('#remote')?.getAttributeNS('http://www.w3.org/1999/xlink', 'href'), null);
  assert.equal(svg.querySelector('#embedded')?.getAttribute('href'), null);
  assert.equal(svg.querySelector('#raster')?.getAttribute('href'), 'data:image/png;base64,aGVsbG8=');
  dom.window.close();
});

test('CSV exports neutralize formula text and preserve numeric values and CSV quoting', () => {
  const csv = toCsv(['name', 'value'], [['=1+1', -3], [' \t@SUM(A1)', 2], ['a,"b"', null], ['\ttext', 1]]);
  assert.ok(csv.includes("'=1+1,-3"));
  assert.ok(csv.includes("' \t@SUM(A1),2"));
  assert.ok(csv.includes('"a,""b""",'));
  assert.ok(csv.includes("'\ttext,1"));
});

test('tooltip text cannot inject HTML markup', () => {
  const dom = new JSDOM();
  dom.window.document.body.innerHTML = `<strong>${escapeHtml('<img src=x onerror="alert(1)"> & equipment')}</strong>`;
  assert.equal(dom.window.document.querySelector('img'), null);
  assert.equal(dom.window.document.body.textContent, '<img src=x onerror="alert(1)"> & equipment');
  dom.window.close();
});
