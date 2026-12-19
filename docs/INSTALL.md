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
Set a strong `NARAD_API_KEY` in `backend/.env` first, then
`TRIMURTI_HOST=0.0.0.0 scripts/start.sh` (macOS/Linux) and reach it over a
trusted LAN or VPN (e.g. Tailscale). Never expose it to the public internet
without auth and TLS in front.

## Optional cloud deployment
See `docs/CLOUD_DEPLOYMENT.md` (Docker/Render, PostgreSQL, bearer auth).
Local-only capabilities (computer control, local voice) report unavailable
in cloud rather than simulating results.
