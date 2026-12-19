# TRIMURTI User Guide

## Start
- macOS/Linux: `scripts/install.sh` once, then `scripts/start.sh`.
  Open http://127.0.0.1:5173
- Windows: `windows\install.ps1` once, then `windows\start.ps1`.
- Add provider keys in `backend/.env` (copy of `backend/.env.example`).
  Without any key the app still starts; chat reports that no provider is
  configured instead of inventing an answer. Ollama works fully offline.

## Using NARAD
- Type a directive and press Enter (Shift+Enter for a new line), or use
  voice mode: hold/tap the mic, speak in English, Hindi or Hinglish, and
  interrupt speech at any time with STOP/INTERRUPT.
- Left drawer: conversations, Smriti memory, Knowledge base, Agent Tools,
  Settings. Right rail: provider, task engine and subsystem status.
  On a phone both become drawers; the composer stays at the bottom.
- `DRY RUN: ON` previews agent actions without executing them. Sensitive
  actions always ask for approval first; use STOP AGENT to halt execution.
- Subsystem status shows only what the backend reported. `UNKNOWN` means
  "not reported", not "broken" — check the backend is running.

## Memory & knowledge
Ask NARAD to remember a fact, or manage entries in Smriti Memory. Upload
documents in Knowledge Base to search them in chat.

## Troubleshooting
- HUD shows OFFLINE/UNKNOWN: backend not running or wrong port (8000).
- "No provider" replies: add a key to `backend/.env` or start Ollama.
- Mic blocked: allow microphone permission for the site in your browser.
- Slow on low-RAM machines: see the low-resource profile in `docs/INSTALL.md`.
