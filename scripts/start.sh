#!/usr/bin/env bash
# TRIMURTI launcher for macOS / Linux: backend on :8000, frontend dev on :5173.
# Compatible with macOS system bash 3.2 (no `wait -n`).
# Remote access: do NOT use TRIMURTI_HOST=0.0.0.0 with the Vite dev server —
# its /api proxy only injects auth for loopback requests, so LAN clients
# cannot authenticate, and without NARAD_API_KEY the backend is wide open.
# For remote use, build the frontend and serve it from the backend behind a
# reverse proxy/VPN with NARAD_API_KEY set (see docs/INSTALL.md).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
HOST="${TRIMURTI_HOST:-127.0.0.1}"
PORT="${TRIMURTI_PORT:-8000}"
BACKEND_PID=""
FRONTEND_PID=""

cleanup() {
  trap - EXIT INT TERM
  [ -n "$BACKEND_PID" ] && kill "$BACKEND_PID" 2>/dev/null || true
  [ -n "$FRONTEND_PID" ] && kill "$FRONTEND_PID" 2>/dev/null || true
  # Give children a moment, then force-kill survivors (npm/vite wrappers).
  sleep 1
  [ -n "$BACKEND_PID" ] && kill -9 "$BACKEND_PID" 2>/dev/null || true
  [ -n "$FRONTEND_PID" ] && kill -9 "$FRONTEND_PID" 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

[ -x backend/.venv/bin/python ] || { echo "Run scripts/install.sh first"; exit 1; }
[ -d frontend/node_modules ] || { echo "Run scripts/install.sh first"; exit 1; }

(cd backend && exec .venv/bin/python -m uvicorn app.main:app --host "$HOST" --port "$PORT") &
BACKEND_PID=$!
(cd frontend && exec npm run dev -- --host "$HOST" --port 5173) &
FRONTEND_PID=$!

echo "TRIMURTI backend:  http://$HOST:$PORT  (health: /api/health)"
echo "TRIMURTI frontend: http://$HOST:5173"

# Poll both children; exit (via cleanup trap) when either dies. bash 3.2 safe.
while kill -0 "$BACKEND_PID" 2>/dev/null && kill -0 "$FRONTEND_PID" 2>/dev/null; do
  sleep 1
done
echo "A TRIMURTI process exited; shutting down the other." >&2
exit 1
