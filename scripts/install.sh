#!/usr/bin/env bash
# TRIMURTI installer for macOS / Linux. Idempotent, no sudo.
# Requires Python 3.10+ and Node.js 18+ (checked, with versions printed).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

command -v python3 >/dev/null || { echo "python3 is required (3.10+)"; exit 1; }
command -v node >/dev/null || { echo "Node.js is required (18+)"; exit 1; }
command -v npm >/dev/null || { echo "npm is required (ships with Node.js)"; exit 1; }

python3 -c 'import sys; assert sys.version_info >= (3,10), "Python 3.10+ required, found " + sys.version.split()[0]'
node -e 'const v=parseInt(process.versions.node.split(".")[0],10); if (v<18) { console.error("Node.js 18+ required, found "+process.version); process.exit(1); }'
echo "Python: $(python3 --version 2>&1)  Node: $(node --version)  npm: $(npm --version)"

if [ ! -d backend/.venv ]; then
  python3 -m venv backend/.venv
fi
# Verify the venv interpreter too (a stale venv can pin an old Python).
backend/.venv/bin/python -c 'import sys; assert sys.version_info >= (3,10), "backend/.venv Python is too old (" + sys.version.split()[0] + "); delete backend/.venv and re-run"'
# No pip self-upgrade: the bundled pip is sufficient and upgrading it is an
# unnecessary network mutation on locked-down machines.
backend/.venv/bin/python -m pip install -r backend/requirements.txt

if [ ! -f backend/.env ]; then
  cp backend/.env.example backend/.env
  echo "Created backend/.env from template — add your provider keys there."
fi

cd frontend
# npm ci = clean, lockfile-exact install (deletes node_modules first).
# Use it for reproducible installs; fall back to npm install only when no
# lockfile exists (which would mean dependencies are not pinned).
if [ -f package-lock.json ]; then npm ci --no-audit --no-fund; else npm install --no-audit --no-fund; fi
npm run build
echo "TRIMURTI installed. Start with: scripts/start.sh"
