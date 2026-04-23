#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"

echo "==> Starting FastAPI backend on :8000"
"$ROOT/backend/.venv/bin/python3" -m uvicorn app.main:app --reload --port 8000 --app-dir "$ROOT/backend" &
BACKEND_PID=$!

echo "==> Starting Next.js frontend on :3000"
cd "$ROOT/frontend" && npm run dev &
FRONTEND_PID=$!

trap "kill $BACKEND_PID $FRONTEND_PID 2>/dev/null; exit" INT TERM

echo "==> Both servers started. Press Ctrl+C to stop."
wait
