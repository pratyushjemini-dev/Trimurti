# Testing this branch on a MacBook Air (M5) without touching your existing install

Everything below happens in a **separate clone** at `~/Trimurti-review`, on
**different ports** (backend 8011, frontend 5174), with its **own database,
KOSHA vault, `.env`, venv and `node_modules`**. Your existing TRIMURTI
installation, its database and its keys are not read or modified. Delete the
folder at the end and nothing remains.

Prerequisites: Python 3.10+ (`python3.12` used below; any 3.10+ works),
Node.js 18+, git. Check with `python3.12 --version` and `node --version`.

## 1. Clone the review copy

```bash
git clone https://github.com/pratyushjemini-dev/Trimurti.git ~/Trimurti-review
cd ~/Trimurti-review
git checkout dev/trimurti-autonomous-v1
git log --oneline -1   # expect the dev-branch head, not main
```

## 2. Backend (isolated venv, DB and vault)

```bash
cd ~/Trimurti-review/backend
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install pytest pytest-asyncio requests   # test-only deps
cp .env.example .env
```

`backend/.env` in this review copy is the only place keys go (step 5). The
run command below overrides the database and vault locations to files inside
the review folder, regardless of what `.env` says:

```bash
cd ~/Trimurti-review/backend
DATABASE_URL="sqlite:///$HOME/Trimurti-review/review.db" \
KOSHA_DIR="$HOME/Trimurti-review/kosha-vault" \
SMRITI_GRAPH_PATH="$HOME/Trimurti-review/smriti-graph.json" \
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8011
```

Leave that terminal running. In a second terminal:

```bash
curl -s http://127.0.0.1:8011/health
curl -s http://127.0.0.1:8011/api/subsystems/status
curl -s -X POST http://127.0.0.1:8011/api/chat \
  -H 'Content-Type: application/json' -d '{"message":"hello"}'
```

With no provider keys the chat reply is an honest "providers unavailable"
error — that is the expected no-fake-success behaviour, not a failure.

## 3. Frontend (port 5174, proxying to the review backend)

The Vite dev proxy normally targets `http://127.0.0.1:8000` (your existing
install). `NARAD_BACKEND_URL` overrides it so this copy talks only to the
review backend on 8011. The dev-auth proxy reads `NARAD_API_KEY` from this
copy's `backend/.env` and injects it server-side for loopback requests only.

```bash
cd ~/Trimurti-review/frontend
npm ci --no-audit --no-fund
NARAD_BACKEND_URL=http://127.0.0.1:8011 npm run dev -- --port 5174
```

Open http://127.0.0.1:5174 — subsystem panel should show reported statuses
(UNKNOWN/PARTIAL where unconfigured), never invented ONLINE values.

Frontend tests and production build:

```bash
cd ~/Trimurti-review/frontend
npm test
npm run build
```

## 4. Backend tests

```bash
cd ~/Trimurti-review/backend
PYTHONPATH=. .venv/bin/python -m pytest tests/ -q -p no:cacheprovider \
  --ignore=tests/test_live_e2e.py --ignore=tests/test_v32_live_e2e.py \
  --ignore=tests/test_v4_live_e2e.py --ignore=tests/test_v5_live_e2e.py \
  --ignore=tests/test_v6_live_e2e.py -rs
```

`-rs` prints every skip reason. On the Mac, the darwin desktop/screen tests
that skip on Linux should run; voice/HF/Ollama tests run only if those
engines/models are installed (step 6). Note: `conftest.py` starts a test
server on port 8000 if nothing is listening there — if your existing
installation is running on 8000 it is reused read-only for health checks;
stop it first if you want a fully isolated run, or set `SKIP_LIVE_SERVER=1`
(some DB-dependent tests then fail, as documented in `docs/TEST_RESULTS.md`).

Prerequisite suites individually:

```bash
PYTHONPATH=. .venv/bin/python -m pytest tests/test_v4_computer_agent.py \
  tests/test_v5_trinetra.py tests/test_v81_computer_execution.py -q -rs
PYTHONPATH=. .venv/bin/python -m pytest tests/test_v7_voice.py tests/test_tts.py -q -rs
PYTHONPATH=. .venv/bin/python -m pytest tests/test_ollama.py tests/test_v71_local_ai.py -q -rs
```

## 5. Adding provider keys (review copy only)

Edit `~/Trimurti-review/backend/.env` and set any of `GROQ_API_KEY`,
`NVIDIA_API_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`,
`OPENROUTER_API_KEY`. Restart the backend (step 2 command) and repeat the
chat curl — you should now get a real model reply with provider/model
metadata. Optionally set `KOSHA_FERNET_KEY` (generate:
`.venv/bin/python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`)
to verify encrypted-vault status. Do not copy your production `.env` in;
type only the keys you want to test.

## 6. Optional: Ollama and local voice

```bash
ollama serve            # if not already running
ollama pull qwen3.5:0.8b   # the configured OLLAMA_MODEL default
```

The Ollama tests gate on the daemon **and** that model being present in
`/api/tags`. Voice extras are heavy and optional:

```bash
cd ~/Trimurti-review/backend
.venv/bin/python -m pip install faster-whisper
brew install espeak-ng   # IndicVoice grapheme-to-phoneme, macOS only
```

Chatterbox/IndicVoice installs are larger; the status endpoints and browser
speech fallback work without them, and the tests skip per-engine with the
missing engine named.

## 7. Cleanup

Stop both servers (Ctrl-C in each terminal), then:

```bash
rm -rf ~/Trimurti-review
```

Your existing installation was never modified: separate directory, venv,
`node_modules`, `.env`, database (`review.db`), KOSHA vault and ports.
