.PHONY: setup dev test ingest tiles

PYTHON := backend/.venv/bin/python3
PYTEST := backend/.venv/bin/pytest

setup:
	@echo "==> Installing backend dependencies"
	cd backend && python3 -m venv .venv && .venv/bin/pip install --quiet --upgrade pip && \
		.venv/bin/pip install --quiet fastapi "uvicorn[standard]" duckdb ollama sqlglot shapely pydantic httpx pytest pytest-asyncio
	@echo "==> Installing frontend dependencies"
	cd frontend && npm install --silent
	@echo "==> Setup complete"

dev:
	@echo "==> Starting backend on :8000 and frontend on :3000"
	@trap 'kill %1 %2 2>/dev/null' EXIT; \
		$(PYTHON) -m uvicorn app.main:app --reload --port 8000 --app-dir backend & \
		cd frontend && npm run dev & \
		wait

test:
	@echo "==> Running backend tests"
	cd backend && .venv/bin/pytest tests/ -v
	@echo "==> (No frontend tests configured yet)"

ingest:
	@echo "==> Running ingestion scripts"
	cd backend && .venv/bin/python ../ingestion/01_geometries.py
	cd backend && .venv/bin/python ../ingestion/02_permits.py
	cd backend && .venv/bin/python ../ingestion/03_parcels.py
	cd backend && .venv/bin/python ../ingestion/04_historical_assessments.py
	cd backend && .venv/bin/python ../ingestion/05_employment.py

tiles:
	@echo "==> Downloading Portland area Protomaps tiles (~13MB)"
	@mkdir -p data/tiles
	pmtiles extract https://build.protomaps.com/20251201.pmtiles data/tiles/portland.pmtiles \
		--bbox=-122.85,45.40,-122.50,45.60 --maxzoom=14
	@echo "==> Tiles written to data/tiles/portland.pmtiles"
