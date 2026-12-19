# TRIMURTI Checkpoint — frontend/docs/scripts workstream

Branch: `dev/trimurti-autonomous-v1`. Nothing committed or pushed by this
workstream. Backend (`backend/app/**`) untouched here.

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
