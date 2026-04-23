# CLAUDE.md

Context for Claude Code working on this repository.

## Project

CEID Economic Intelligence — a local PoC that answers natural-language questions about economic conditions in Portland's Central Eastside Industrial District. User asks a question; system returns a map, a chart, and a brief narrative. Runs on a single MacBook Pro M3 (16GB) with no external API calls.

## Authoritative documents

- **PRD.md** — the specification. Refer to section numbers (e.g., PRD §5.3) rather than repeating content.
- **PROMPTS.md** — sequenced build prompts. Work one prompt at a time, in order. Verify acceptance criteria before moving on.
- **DIARY.md** — running build log. Add an entry after finishing each prompt or hitting a meaningful decision.

## Stack

- Frontend: Next.js 14 + TypeScript + Tailwind + shadcn/ui + react-map-gl (MapLibre) + Recharts
- Backend: Python FastAPI sidecar on localhost:8000
- Database: DuckDB with spatial extension at `data/ceid.duckdb`
- LLM: Ollama running Qwen 2.5 Coder 7B on localhost:11434
- Tiles: Protomaps `.pmtiles` served by FastAPI; validator: sqlglot

## Non-negotiables

- No external network calls at runtime.
- Generated SQL must be viewable for every query, success or failure (PRD §9.3).
- Narrative text only references numbers present in the query result. No hallucination.
- Failed free-text queries: keep input, show SQL, render no fabricated data anywhere.
- Read-only DuckDB. SELECT-only SQL. 10-second query timeout.

Small commits, frequent DIARY updates, test before claiming done.
