# Installing TRIMURTI

Requirements: Python 3.10+, Node.js 18+. No paid services required; every
provider key is optional and Ollama/local models run offline.

## macOS (Apple Silicon) / Linux
```bash
scripts/install.sh   # venv + backend deps + frontend build, idempotent, no sudo
scripts/start.sh     # backend :8000, frontend :5173
```
Voice extras (local Whisper/Chatterbox/IndicVoice) are optional and heavy;
the browser speech fallback works without them. On macOS, IndicVoice needs
`brew install espeak-ng`.

## Windows 10, low-resource (8 GB RAM)
```powershell
windows\install.ps1
windows\start.ps1
```
Low-resource profile — in `backend/.env` disable heavy subsystems and prefer
a small local model or a cloud provider:
```env
SUBSYSTEM_VOICE_ENABLED=False
SUBSYSTEM_VISION_ENABLED=False
SUBSYSTEM_LOCAL_AI_ENABLED=False
OLLAMA_ENABLED=False
```
Keep `HOST=127.0.0.1`. Expect the HUD + chat + memory to run comfortably;
local TTS/vision models are the memory-heavy parts.

## Subsystem disable flags
`SUBSYSTEM_VOICE_ENABLED`, `SUBSYSTEM_VISION_ENABLED`,
`SUBSYSTEM_SCHEDULER_ENABLED`, `SUBSYSTEM_LOCAL_AI_ENABLED`,
`OLLAMA_ENABLED` (all in `backend/.env`). Disabled subsystems report
honestly as disabled/unavailable rather than pretending to run.

## Remote browser access
Use the **built SPA served by the backend**, not the Vite dev server:

```bash
cd frontend && npm run build && cd ..
# backend/.env must contain a strong NARAD_API_KEY (generate one:
#   python3 -c "import secrets; print(secrets.token_urlsafe(32))")
cd backend && .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
The backend serves `frontend/dist` at `/` and the API under `/api`, both
behind the `NARAD_API_KEY` bearer check. Put a reverse proxy with TLS
(Caddy/nginx) or a VPN (e.g. Tailscale) in front; only then expose it beyond
loopback.

Warnings:
- `vite --host` / `TRIMURTI_HOST=0.0.0.0 scripts/start.sh` is **not** a safe
  remote path: the Vite `/api` proxy injects `NARAD_API_KEY` only for
  loopback requests, so LAN browsers cannot authenticate — and if
  `NARAD_API_KEY` is unset, the backend itself has no auth at all, so a
  LAN-exposed instance is fully open to anyone on the network.
- Never expose TRIMURTI to the public internet without `NARAD_API_KEY`
  **and** TLS/VPN in front. It can run tools on the host.

## Optional cloud deployment
See `docs/CLOUD_DEPLOYMENT.md` (Docker/Render, PostgreSQL, bearer auth).
Local-only capabilities (computer control, local voice) report unavailable
in cloud rather than simulating results.
