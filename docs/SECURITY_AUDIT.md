# TRIMURTI Security Audit

Scope of this pass: frontend, docs, scripts. Backend code was audited by the
backend workstream; items below marked *frontend-verified* were checked and
fixed here, the rest are stated as design/known limitations, not as verified
backend results.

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
  fixed to `node --test tests/*.test.js`; build verified.

## Design controls (backend, verify in backend report)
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

## Subsystem classification
Classification reflects code presence + frontend reporting honesty at this
checkpoint; runtime verification belongs to the backend test report.
| Subsystem | Class | Reason |
|---|---|---|
| NARAD | Operational | Chat/SSE/router wired end-to-end in HUD |
| MANTHAN | Partial | Planning code present; depth depends on provider |
| SMRITI | Operational | Memory + knowledge UI and APIs present |
| KRIYA | Partial | Tools + policy present; OS automation is platform-dependent |
| TRINETRA | Partial | Vision present; needs provider/screen permission |
| VAANI | Partial | Browser voice works; local STT/TTS need optional models |
| CHETAN | Partial | Scheduler/monitors present; long-run behaviour unverified here |
| SUTRA | Partial | API/plugin surface present; MCP depth unverified here |
| KOSHA | Partial | Storage/backup present; cross-device sync unverified here |
| BHUVANADRISHTI | Partial | World-context service present; data sources need keys/network |
