import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const read = (p) => readFileSync(join(root, p), 'utf8');
function walk(dir) {
  return readdirSync(dir).flatMap((n) => {
    const p = join(dir, n);
    return statSync(p).isDirectory() ? walk(p) : [p];
  });
}
const srcFiles = walk(join(root, 'src')).filter((p) => /\.(jsx|js|css)$/.test(p));
const src = srcFiles.map((p) => readFileSync(p, 'utf8')).join('\n');

test('keyboard focus is visible and motion can be reduced', () => {
  const css = read('src/index.css');
  assert.match(css, /:focus-visible/);
  assert.match(css, /prefers-reduced-motion:\s*reduce/);
});

test('touch targets and portrait reflow rules exist', () => {
  const css = read('src/index.css');
  assert.match(css, /pointer:\s*coarse/);
  assert.match(css, /min-height:\s*44px/);
  assert.match(css, /overflow-x:\s*hidden/);
  assert.match(css, /max-width:\s*767px/);
});

test('zoom is not disabled', () => {
  const html = read('index.html');
  assert.doesNotMatch(html, /user-scalable=no|maximum-scale/);
});

test('no simulated/mock success copy in the UI', () => {
  assert.doesNotMatch(src, />SIMULATED|mock success/i); // detecting a mock provider to label it is required; presenting it as success is not
});

test('subsystem status defaults to UNKNOWN, never ONLINE', () => {
  const panel = read('src/components/hud/SubsystemsStatus.jsx');
  assert.match(panel, /fallback = 'UNKNOWN'/);
  assert.doesNotMatch(panel, /getSubStatus\('[a-z_]+', 'ONLINE'\)/);
  for (const name of ['Chetan', 'Sutra', 'Kosha', 'Bhuvanadrishti']) {
    assert.match(panel, new RegExp(name));
  }
});

test('offline fallbacks do not invent a provider or memory state', () => {
  const api = read('src/services/api.js');
  assert.doesNotMatch(api, /subsystem_status: 'ONLINE'/);
  assert.match(api, /active_provider: 'unknown'/);
});
