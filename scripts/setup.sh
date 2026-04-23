#!/usr/bin/env bash
set -euo pipefail

echo "==> Setting up backend"
cd "$(dirname "$0")/../backend"
python3 -m venv .venv
.venv/bin/pip install --quiet --upgrade pip
.venv/bin/pip install --quiet fastapi "uvicorn[standard]" duckdb ollama sqlglot shapely pydantic httpx pytest pytest-asyncio

echo "==> Setting up frontend"
cd "$(dirname "$0")/../frontend"
npm install --silent

echo "==> Done. Run 'make dev' to start both servers."
