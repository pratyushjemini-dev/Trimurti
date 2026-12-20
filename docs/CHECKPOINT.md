# TRIMURTI Checkpoint — frontend/docs/scripts workstream

Branch: `dev/trimurti-autonomous-v1`, committed, pushed, and open as PR #1
(do not merge until owner review on MacBook).

## Done
- Anti-slop frontend pass: honest UNKNOWN subsystem/voice/local-AI status
  (fetch `/api/subsystems/status`, fallback runtime-truth/health), no
  simulated-success copy, no hardcoded counts, aria-labels, focus-visible,
  prefers-reduced-motion, 44px coarse-pointer targets, zoom enabled,
  contrast fix, 100dvh + drawer max-widths for 9:16 portrait.
- `frontend/tests/accessibility.test.js` added (6 static checks).
- Fixed `test:auth` script for Node 24; added `npm test` alias.
- Docs: ARCHITECTURE, USER_GUIDE, INSTALL, SECURITY_AUDIT, this checkpoint;
  root `DESIGN.md` and `.env.example` pointer.
- Scripts: `scripts/install.sh`, `scripts/start.sh` (idempotent, no sudo).
  Windows scripts reviewed (`windows/install.ps1`, `start.ps1` already cover
  install/launch incl. low-RAM profile) — left unchanged.

## Verified (actual runs)
- `npm install`: 135 packages.
- `npm run build`: PASS — 1512 modules, dist JS 363.09 kB (gzip 96.04 kB),
  CSS 63.13 kB (gzip 10.88 kB).
- `npm run test:auth`: PASS — 15/15 tests (6 new accessibility/honesty,
  4 markdown, 5 dev-auth).

## Resume / remaining
- Backend test results and subsystem runtime classification: backend
  workstream report; update SECURITY_AUDIT table from it.
- Visual check on a real 9:16 device/emulator and keyboard-only pass.
- Code-split the frontend bundle; audit remaining icon-only buttons in
  modals not covered by title-based aria-labels.
- README still mentions a simulated core — update once backend confirms
  mock provider removal (README body not rewritten in this pass).

## Update 2026-12-19 (integration pass)
- CHETAN auto-starts in app lifespan (respecting SUBSYSTEM_SCHEDULER_ENABLED).
- `cryptography` added to backend requirements; KOSHA Fernet verified.
- Backend: 476 passed / 51 prerequisite-skipped / 0 failed. Frontend 15/15.
- Simulated mock-narad provider removed; OpenAI + Anthropic are real.
- See docs/TEST_RESULTS.md for exact commands and unverified areas.
- Next: run prerequisite suites on owner's Mac/Windows node with provider
  keys + Ollama + voice models; then merge dev branch after review.

## Update 2026-12-19 (second pass)
- PR #1 kept open at owner's instruction; second-pass review of all 56 files.
- Test gating is per-prerequisite with full nodeids (per voice engine,
  torch+transformers+sentence-transformers for HF, Ollama daemon+model probe,
  darwin-only Apple tests). Software-only tests un-skipped: mocked Ollama
  phase-2 pair, honest voice/TTS status, truthful-vision, HF registration.
- `scripts/start.sh` is bash 3.2 compatible; `install.sh` checks Node>=18 and
  venv Python, no pip self-upgrade. `npm test` uses explicit files
  (Windows-safe). Vite proxy target overridable via `NARAD_BACKEND_URL`.
- Remote-access docs corrected (built SPA + API key + proxy/VPN).
- `docs/MACBOOK_TEST.md`: side-by-side review-copy instructions that do not
  touch the existing installation (ports 8011/5174, isolated DB/KOSHA dirs).
