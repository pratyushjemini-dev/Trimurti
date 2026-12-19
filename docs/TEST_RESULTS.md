# TRIMURTI — Verified Test Results (2026-12-19, Linux VM, Python 3.12, Node 24)

Actual runs, not estimates. Environment: no cloud provider keys, no Ollama
daemon, no local voice/HF models, no macOS/Windows desktop session.

## Backend
```bash
cd backend
PYTHONPATH=. .venv/bin/python -m pytest tests/ -q -p no:cacheprovider \
  --ignore=tests/test_live_e2e.py --ignore=tests/test_v32_live_e2e.py \
  --ignore=tests/test_v4_live_e2e.py --ignore=tests/test_v5_live_e2e.py \
  --ignore=tests/test_v6_live_e2e.py
```
(The five `test_*live_e2e.py` files need a live server plus configured providers.)

**476 passed, 51 skipped, 0 failed** (66.8s)

The 51 skips are prerequisite-gated in `backend/tests/conftest.py`, each with
the missing prerequisite named: macOS/Windows desktop control & screen
capture, local voice models (faster-whisper/chatterbox/indicvoice), local HF
runtime, Ollama daemon, chatterbox-tts, or configured cloud provider keys.
On a machine with those prerequisites the same tests run for real.

New suites: `test_trimurti_providers_openai_anthropic.py` (17 tests, mocked
HTTP wire format) and `test_trimurti_subsystems.py` (13 tests) — all passing.

Baseline before this work in the same environment: 470 passed, 53 failed.
Root-cause fixes included: IPv6 `NO_PROXY` entries crashing httpx client
construction, status-dict key mismatch, `search_web` tool alias missing from
the action policy, a time-bombed scheduler test, root route unregistered when
`frontend/dist` exists, and the simulated `mock-narad` provider being
reachable as a successful chat response (removed entirely).

## Frontend
- `npm run build`: PASS — JS 363.09 kB (gzip 96.04), CSS 63.13 kB (gzip 10.88)
- `npm test`: **18/18 pass** after second pass (accessibility, markdown, dev-auth, subsystem-status normalization); explicit test files, Windows-safe

## Live smoke (uvicorn + TestClient)
- `GET /health` 200, `GET /` 200 (built SPA), `GET /api/subsystems/status` 200
- `POST /api/chat` with no keys: honest "all providers unavailable" error,
  no simulated reply
- BHUVANADRISHTI weather: honest 502 on upstream Open-Meteo 429 (shared
  egress IP); success/cache/offline paths verified with mocked HTTP in tests
- KOSHA Fernet: ciphertext verified on disk, plaintext round-trip OK
- Benchmark: 50× `GET /health` via TestClient in 0.19s; startup ≈2.7s

## Not verified here (needs owner's hardware/keys)
Live OpenAI/Anthropic/Groq/etc. calls, Ollama, VAANI voice models, TRINETRA
screen capture, KRIYA desktop control on macOS/Windows, real-device 9:16
visual pass, Windows 10 8GB install.

## Second pass (2026-12-19 late)
Independent code review of all 56 changed files found and fixed: subsystem
panel shape mismatch (critical), auth fail-open in cloud, Anthropic vision
conversion, explicit-provider override, SUTRA self-asserted confirmation,
KOSHA index overwrite/aliasing, dead subsystem flags, event-loop blocking,
plus medium/low items documented in PR #1. Software-only skipped tests were
un-skipped; remaining skips gate per-engine/per-model/per-OS.

Backend: **511 passed, 43 skipped, 0 failed**. Frontend: **18/18**, build pass.
