#!/usr/bin/env bash
# TRIMURTI launcher for macOS / Linux: backend on :8000, frontend dev on :5173.
# Set TRIMURTI_HOST=0.0.0.0 only behind a trusted network/VPN and with
# NARAD_API_KEY set in backend/.env (remote browser access).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
HOST="${TRIMURTI_HOST:-127.0.0.1}"
PORT="${TRIMURTI_PORT:-8000}"

[ -x backend/.venv/bin/python ] || { echo "Run scripts/install.sh first"; exit 1; }
[ -d frontend/node_modules ] || { echo "Run scripts/install.sh first"; exit 1; }

cleanup() { kill "${BACKEND_PID:-}" "${FRONTEND_PID:-}" 2>/dev/null || true; }
trap cleanup EXIT INT TERM

(cd backend && .venv/bin/python -m uvicorn app.main:app --host "$HOST" --port "$PORT") &
BACKEND_PID=$!
(cd frontend && npm run dev -- --host "$HOST" --port 5173) &
FRONTEND_PID=$!

echo "TRIMURTI backend:  http://$HOST:$PORT  (health: /api/health)"
echo "TRIMURTI frontend: http://$HOST:5173"
wait -n "$BACKEND_PID" "$FRONTEND_PID" 2>/dev/null || wait
