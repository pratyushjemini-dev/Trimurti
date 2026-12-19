# TRIMURTI Architecture

Single-user personal AI OS. FastAPI backend (`backend/app`), React/Vite HUD
(`frontend/src`), SQLite locally / PostgreSQL in cloud, SSE streaming chat.

## Subsystems
| Subsystem | Role | Where |
|---|---|---|
| NARAD | Conversation + orchestration, model routing, failover | `app/core/narad.py`, `app/core/router.py` |
| MANTHAN | Reasoning, planning, specialist delegation | `app/services/manthan.py`, `planner.py` |
| SMRITI | Persistent memory, retrieval, knowledge graph | `app/services/smriti.py`, `knowledge.py`, `knowledge_graph.py` |
| KRIYA | Permission-controlled tools/automation | `app/services/kriya/`, `action_policy.py` |
| TRINETRA | Screen/vision intelligence | `app/services/trinetra.py`, `vision/` |
| VAANI | Voice: local STT/TTS, English/Hindi/Hinglish | `app/services/stt/`, `tts/`, `frontend/src/services/voice.js` |
| CHETAN | Proactive monitors, scheduling, background tasks | `app/services/chetan.py`, `scheduler.py`, `task_engine.py` |
| SUTRA | API/MCP/plugin surface | `app/services/sutra.py`, `app/api/` |
| KOSHA | Secure personal storage, backup | `app/services/kosha.py`, `backup.py` |
| BHUVANADRISHTI | Geographic/environmental/world context | `app/services/bhuvanadrishti.py` |

Status is reported, never assumed: the HUD reads `GET /api/subsystems/status`
(normalized by `frontend/src/services/subsystemStatus.js`); if that fails it
falls back to runtime-truth data, and anything still unreported renders
`UNKNOWN`, never a guessed ONLINE.

## Model routing
Providers: NVIDIA NIM, Google Gemini, OpenAI, Anthropic, OpenRouter, Groq,
Ollama, plus a generic OpenAI-compatible gateway and local Hugging Face.
Routing is capability-based (fast/general/reasoning/coding/vision/tool/local)
with failover on 429/5xx/timeout, cooldowns, and honest `unconfigured`
states when a key is missing. A missing key must never crash the app and a
provider response must never be simulated.

## Safety boundaries
- KRIYA actions pass an action policy; sensitive/irreversible actions need
  explicit approval; dangerous shell/root actions are blocked.
- `NARAD_API_KEY` bearer auth for non-loopback/cloud use; the Vite dev proxy
  injects it server-side for loopback only, so it never reaches the browser.
- Rate limiting and request-size limits in backend config.
- Secrets live only in `backend/.env` (git-ignored); see `backend/.env.example`.

## Frontend
Three zones (conversations drawer / chat / telemetry rail) collapsing to a
single column with drawers in portrait. See `DESIGN.md` for the binding
visual and anti-slop rules.

Fonts (Chakra Petch/Inter/JetBrains Mono) load from Google Fonts; offline
use falls back to system fonts until self-hosting lands.
