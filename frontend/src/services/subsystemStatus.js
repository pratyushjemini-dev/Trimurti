// Normalizes /api/subsystems/status payloads into the key map the HUD uses.
// Backend returns {subsystems: [{name: "NARAD", status: "operational"|"partial"|"blocked"}]};
// runtime-truth returns a dict. Both become {core: "ONLINE", chetan: "PARTIAL", ...}.
const NAME_TO_KEY = {
  NARAD: 'core', MANTHAN: 'manthan', SMRITI: 'smriti', KRIYA: 'kriya',
  TRINETRA: 'trinetra', VAANI: 'vani', CHETAN: 'chetan', SUTRA: 'sutra',
  KOSHA: 'kosha', BHUVANADRISHTI: 'bhuvanadrishti',
};
const STATUS_MAP = { operational: 'ONLINE', partial: 'PARTIAL', blocked: 'BLOCKED' };

export function normalizeSubsystems(payload) {
  if (!payload) return null;
  const list = Array.isArray(payload) ? payload : payload.subsystems;
  if (Array.isArray(list)) {
    const out = {};
    for (const item of list) {
      const key = NAME_TO_KEY[String(item?.name || '').toUpperCase()];
      if (key) out[key] = STATUS_MAP[String(item?.status || '').toLowerCase()] || 'UNKNOWN';
    }
    return Object.keys(out).length ? out : null;
  }
  if (list && typeof list === 'object') {
    const out = {};
    for (const [k, v] of Object.entries(list)) {
      const s = typeof v === 'string' ? v : v?.status;
      if (s) out[k] = STATUS_MAP[String(s).toLowerCase()] || String(s).toUpperCase();
    }
    return Object.keys(out).length ? out : null;
  }
  return null;
}
