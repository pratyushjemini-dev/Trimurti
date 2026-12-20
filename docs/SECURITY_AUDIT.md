# TRIMURTI Security Audit

Scope: full second-pass review of the 56 files changed on
`dev/trimurti-autonomous-v1` (PR #1, kept open, not merged), frontend and
backend. Backend controls below were audited in code and covered by the
backend test suite; remaining items are stated as known limitations.

## Fixed in this pass (frontend-verified)
- Subsystem panel defaulted every subsystem to ONLINE and voice/local-AI to
  READY/MPS/CPU/a named model without any backend report. Now defaults to
  UNKNOWN and only shows reported values; header counts "REPORTED ONLINE".
- Offline health fallback invented provider `groq` / model
  `openai/gpt-oss-120b`; memory-status fallback claimed ONLINE. Both now
  report unknown/unreachable.
- Simulated-provider replies are labelled
  `NO PROVIDER // NOT A MODEL RESPONSE`, never presented as success.
- Hardcoded counts/badges ("36 TOOLS", version badges as data) removed.
- Zoom re-enabled (removed `user-scalable=no`), visible keyboard focus,
  `prefers-reduced-motion`, 44px touch targets, aria-labels on icon
  buttons, dim-text contrast raised.
- Broken frontend test script (`node --test tests/` fails on Node 24)
  fixed to explicit test files (also Windows cmd.exe-safe, no shell glob);
  build verified.
- Remote-access docs corrected: built SPA from the backend +
  `NARAD_API_KEY` + reverse proxy/VPN is the supported path; Vite `--host`
  cannot authenticate LAN clients and no-key LAN exposure is unsafe.

## Backend controls (audited)
- Bearer `NARAD_API_KEY` for non-loopback/cloud; Vite proxy injects it
  server-side for loopback only and never overwrites client credentials
  (covered by `frontend/tests/naradDevAuth.test.js`).
- KRIYA action policy with approval for sensitive/irreversible actions;
  dangerous shell/root actions blocked; dry-run mode in the HUD.
- Rate limiting + max request size in backend config.
- Secrets only in git-ignored `backend/.env`; templates carry no real keys.

## Known limitations / residual risks
- Single-user trust model: anyone with the API key or local access is the
  owner. Do not expose to the internet without auth + TLS/VPN.
- Prompt injection via web/document content is mitigated by the action
  policy and approvals, not eliminated; keep approvals on for mutations.
- Local voice/vision models are optional heavyweight dependencies; when
  absent those subsystems must report unavailable (frontend now does).
- Frontend bundle is a single ~363 kB JS chunk; code-splitting is future work.
- Fonts load from Google Fonts (Chakra Petch/Inter/JetBrains Mono): offline
  or firewalled use falls back to system fonts; self-hosting is future work.
- BHUVANADRISHTI uses Open-Meteo, which is keyless — no API key to protect,
  but weather/geocoding queries leave the machine; disable the subsystem if
  that is unacceptable.

## Subsystem classification
From `GET /api/subsystems/status` in the verification environment (Linux VM,
no provider keys/Ollama/voice models/desktop session); classes rise on the
owner's Mac once keys/models/hardware are present.
| Subsystem | Class | Reason |
|---|---|---|
| NARAD | Partial | Orchestrator/router verified; needs a provider key for chat |
| MANTHAN | Partial | Planning verified; LLM reasoning needs a provider |
| SMRITI | Operational | Memory, retrieval, knowledge graph tested |
| KRIYA | Operational | Tools + action policy tested; desktop control is platform-gated |
| TRINETRA | Partial | Truthful-unavailable path tested; capture needs macOS/Windows + vision key |
| VAANI | Partial | Honest status/fallback tested; local engines need optional models |
| CHETAN | Operational | Monitors/scheduler tested, auto-starts in lifespan |
| SUTRA | Operational | Plugin registry + JSON-RPC tested |
| KOSHA | Partial | Vault tested; encryption only with `KOSHA_FERNET_KEY` set |
| BHUVANADRISHTI | Operational | Open-Meteo client (keyless) tested; live calls need network |
