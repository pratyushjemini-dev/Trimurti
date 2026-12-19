import test from 'node:test';
import assert from 'node:assert/strict';
import { normalizeSubsystems } from '../src/services/subsystemStatus.js';

test('backend array payload maps to HUD keys and statuses', () => {
  const payload = { subsystems: [
    { name: 'NARAD', status: 'partial' },
    { name: 'SMRITI', status: 'operational' },
    { name: 'CHETAN', status: 'operational' },
    { name: 'VAANI', status: 'blocked' },
  ]};
  assert.deepEqual(normalizeSubsystems(payload),
    { core: 'PARTIAL', smriti: 'ONLINE', chetan: 'ONLINE', vani: 'BLOCKED' });
});

test('runtime-truth dict payload passes through normalized', () => {
  assert.deepEqual(normalizeSubsystems({ subsystems: { core: { status: 'ONLINE' }, kriya: 'partial' } }),
    { core: 'ONLINE', kriya: 'PARTIAL' });
});

test('empty/garbage payloads return null so fallback engages', () => {
  assert.equal(normalizeSubsystems(null), null);
  assert.equal(normalizeSubsystems({ subsystems: [] }), null);
  assert.equal(normalizeSubsystems({}), null);
});
