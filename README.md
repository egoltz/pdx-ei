# CEID Economic Intelligence

A local proof-of-concept for natural-language economic intelligence focused on Portland's Central Eastside Industrial District (CEID). Ask a question; get a map, a chart, and a plain-language narrative — all from open data, running entirely on your laptop.

## Requirements

- macOS (Apple Silicon recommended)
- Node.js 20+
- Python 3.10+
- [Ollama](https://ollama.com/) installed and `qwen2.5-coder:7b` pulled

## Setup

```bash
# 1. Install all dependencies
make setup

# 2. Pull the LLM (one-time, ~4GB)
ollama pull qwen2.5-coder:7b

# 3. Ingest data (downloads from public sources, ~10–30 min first run)
make ingest

# 4. Start both servers
make dev
```

Then open [http://localhost:3000](http://localhost:3000).

## Development

| Command | Description |
|---------|-------------|
| `make setup` | Install frontend and backend dependencies |
| `make dev` | Run Next.js (port 3000) and FastAPI (port 8000) |
| `make test` | Run backend pytest suite |
| `make ingest` | Download and load all data sources into DuckDB |

## Architecture

- **Frontend:** Next.js 14 + TypeScript + Tailwind + shadcn/ui + react-map-gl (MapLibre) + Recharts
- **Backend:** Python FastAPI at `localhost:8000`
- **Database:** DuckDB with spatial extension at `data/ceid.duckdb`
- **LLM:** Ollama running Qwen 2.5 Coder 7B at `localhost:11434`
- **Tiles:** Protomaps `.pmtiles` served by FastAPI

See `PRD.md` for the full specification.

## No external network calls at runtime

Once set up, the system runs entirely offline. All data is pre-ingested from public sources. The LLM runs locally via Ollama.
# pdx-ei
