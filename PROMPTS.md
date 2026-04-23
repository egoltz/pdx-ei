# PROMPTS.md

Sequenced prompts for building the CEID Economic Intelligence PoC with Claude Code.

## How to use this file

Each numbered section below is a **single prompt** to paste into Claude Code. Prompts are ordered — finish and verify one before starting the next. Each prompt has:

- **Goal:** what this phase produces.
- **Prerequisites:** what must be true before starting.
- **The prompt:** the exact text to give Claude Code (between the `---` rules).
- **Acceptance criteria:** how you know it's done.
- **Notes:** things to watch for, common failure modes.

All prompts assume `PRD.md` is in the repo root and Claude Code can read it. Prompts reference PRD sections by number (e.g., "PRD §5") rather than repeating content.

**Before starting:** make sure PRD.md is committed to the repo Claude Code is working in, and that you have a DIARY.md (see the separate file) for tracking progress.

---

## Prompt 1 — Project scaffolding

**Goal:** a working repository with frontend, backend, and tooling installed, with no functionality yet. Everything should start with one command.

**Prerequisites:** empty repo, `PRD.md` at root, Node 20+, Python 3.11+, Ollama installed.

---

```
Read PRD.md, especially §6 (Architecture). Set up the project scaffolding exactly as specified there. Do not implement any features yet — this prompt is scaffolding only.

Create this structure:

/
  PRD.md                  (already exists)
  DIARY.md                (already exists)
  README.md               (write a brief setup guide)
  Makefile                (top-level commands: setup, dev, ingest, test)
  .gitignore
  .env.example
  frontend/               (Next.js 14 app, TypeScript, Tailwind, shadcn/ui)
    package.json
    next.config.js
    tailwind.config.ts
    tsconfig.json
    app/
      layout.tsx
      page.tsx            (placeholder "CEID Economic Intelligence" heading)
    components/           (empty, for later)
    lib/                  (empty, for later)
  backend/
    pyproject.toml        (use uv or pip, your choice)
    app/
      __init__.py
      main.py             (FastAPI app with one /health endpoint)
      db.py               (empty, for later)
      llm.py              (empty, for later)
      validator.py        (empty, for later)
    tests/
      __init__.py
      test_health.py      (verify /health returns 200)
  data/
    .gitkeep              (DuckDB file goes here, not committed)
  ingestion/
    README.md             (explain this directory; one script per source)
  scripts/
    setup.sh              (installs deps for both frontend and backend)
    dev.sh                (starts both frontend and FastAPI in parallel)

Frontend stack per PRD §6: Next.js 14 App Router, TypeScript strict mode, Tailwind, shadcn/ui (initialize it), react-map-gl + maplibre-gl, recharts.

Backend stack per PRD §6: FastAPI, uvicorn, duckdb, ollama (python client), sqlglot, shapely, pydantic.

The Makefile should have at minimum:
- `make setup` — install all dependencies for frontend and backend
- `make dev` — run both dev servers (Next.js on 3000, FastAPI on 8000)
- `make test` — run pytest for backend and whatever frontend tests exist
- `make ingest` — placeholder; will call ingestion scripts later

Do NOT:
- Ingest any data yet
- Add LLM logic yet
- Wire up the frontend to the backend yet
- Add authentication, logging infrastructure, or Docker

At the end, running `make setup && make dev` should open a Next.js page at localhost:3000 that just says "CEID Economic Intelligence", and curling localhost:8000/health should return {"status": "ok"}.

Update DIARY.md with an entry describing what you did, what decisions you made about tooling versions, and anything unexpected.
```

---

**Acceptance criteria:**

- `make setup` completes without errors.
- `make dev` starts both servers without errors.
- `http://localhost:3000` shows the placeholder page.
- `curl http://localhost:8000/health` returns `{"status":"ok"}`.
- `pytest backend/tests` passes.
- DIARY.md has a new entry.

**Notes:**

- Claude Code will ask about package managers (npm/pnpm/yarn, pip/uv). Pick one and commit. pnpm + uv is a good default.
- If shadcn/ui init fails on initial setup, let Claude Code retry — its init sometimes needs to happen after Tailwind config exists.
- Watch for port conflicts (3000, 8000). Kill any existing dev servers first.

---

## Prompt 2 — CEID boundary and base geometries

**Goal:** the CEID polygon and neighborhood boundaries are downloaded, stored as GeoJSON committed to the repo, and served by a FastAPI endpoint.

**Prerequisites:** Prompt 1 complete.

---

```
Read PRD.md §4.4 (CEID boundary) and §4.5 (neighborhood boundaries).

Tasks:

1. Write an ingestion script at `ingestion/01_geometries.py` that:
   - Queries the Portland COP_OpenData MapServer Business Districts layer.
   - Finds the Central Eastside polygon by name attribute.
   - Exports it as GeoJSON to `data/geometries/ceid.geojson` in EPSG:4326.
   - Downloads the Neighborhood Boundaries dataset from the URL in PRD §4.5.
   - Exports as GeoJSON to `data/geometries/neighborhoods.geojson`.
   - Is idempotent — running it twice should be a no-op if files exist and are recent.

2. The `data/geometries/` directory IS committed to the repo (these are small, stable reference files — overrides the .gitignore for this path).

3. Add FastAPI endpoints in `backend/app/main.py`:
   - `GET /geometries/ceid` — returns the CEID GeoJSON.
   - `GET /geometries/neighborhoods` — returns the neighborhoods GeoJSON.
   - Both should set appropriate Content-Type (application/geo+json).

4. Add a test in `backend/tests/test_geometries.py` that asserts both endpoints return valid GeoJSON with at least one feature.

5. Update the Makefile so `make ingest` calls `python ingestion/01_geometries.py`.

Do NOT yet render these on the map in the frontend — that comes in Prompt 5.

Verify your work: after running `make ingest`, the GeoJSON files should exist, the endpoints should return them, and the test should pass.

Update DIARY.md with: what the ArcGIS query looked like, any quirks in the Business Districts layer naming, the CEID polygon's approximate bounding box, and whether the neighborhood dataset had any gotchas (encoding, null geometries, etc).
```

---

**Acceptance criteria:**

- `data/geometries/ceid.geojson` exists and contains one polygon feature covering roughly SE Portland between I-84 and SE Division.
- `data/geometries/neighborhoods.geojson` exists with ~100 polygon features.
- Both endpoints return valid GeoJSON.
- `pytest backend/tests/test_geometries.py` passes.
- DIARY entry written.

**Notes:**

- The Business Districts layer filter may need trial and error — names like "Central Eastside", "Central Eastside Industrial District", or "CEID" are all possible. Check what's actually there.
- If the ArcGIS query returns nothing, confirm the layer ID by inspecting the MapServer's `/layers` endpoint.
- The neighborhoods dataset is ~100 polygons — small, fine to commit.

---

## Prompt 3 — Permit ingestion

**Goal:** Building Permit Details are downloaded, spatially filtered to the CEID, and loaded into DuckDB.

**Prerequisites:** Prompt 2 complete. CEID polygon exists on disk.

---

```
Read PRD.md §4.1 (building permits) and §5.3 (permits schema).

Tasks:

1. Write `ingestion/02_permits.py` that:
   - Downloads Building Permit Details from PortlandMaps Open Data (see PRD §4.1 for URL).
   - Use the ArcGIS REST API (paginated queries) rather than the Hub download button — it's more reliable for bulk.
   - Loads the `data/geometries/ceid.geojson` polygon and uses it as a spatial filter (either in the ArcGIS query itself via `geometry` parameter, or post-download via shapely).
   - Parses the downloaded records into the schema defined in PRD §5.3.
   - Column mapping: discover actual source column names (observed earlier include `work_type`, `sub_type`, `issue_date`, `valuation`, `status`, `address`) and map to the PRD schema.
   - Handles nulls: records with null geometry should still be loaded (the schema allows null geometry if parcel_id is non-null) — but log how many are dropped or geocoded.
   - Writes results to DuckDB at `data/ceid.duckdb`, table `permits`.
   - Is idempotent: dropping and recreating the table on each run is fine for v1.

2. Initialize the DuckDB file if it doesn't exist. Load the spatial extension (`INSTALL spatial; LOAD spatial;`).

3. Write `backend/app/db.py` with a simple connection helper:
   - `get_connection()` — returns a read-only DuckDB connection to `data/ceid.duckdb`.
   - `get_schema()` — introspects the database and returns table/column metadata.

4. Add a FastAPI endpoint `GET /schema` that returns the schema as JSON. This will be used later by the LLM system prompt.

5. Add a test that:
   - Asserts the permits table exists.
   - Asserts row count is > 0 and < some sanity bound (e.g., < 500,000).
   - Asserts required columns from PRD §5.3 are present.

6. Update Makefile: `make ingest` now runs both 01_geometries and 02_permits.

Write a short section in DIARY.md covering: total permit count in the CEID, breakdown by work_type, breakdown by sub_type, oldest and newest issue_date, and any records dropped during ingestion with reasons.
```

---

**Acceptance criteria:**

- `data/ceid.duckdb` exists and contains a `permits` table.
- Row count is reasonable (rough expectation: thousands of records for the CEID over the full history; exact number depends on source coverage).
- All PRD §5.3 columns are present.
- `GET /schema` returns the `permits` table with its columns.
- DIARY entry includes the counts requested.

**Notes:**

- ArcGIS REST queries have a default record limit (often 1000 or 2000). Pagination via `resultOffset` is required for full extracts.
- Some ArcGIS layers require `outFields=*` and `returnGeometry=true` explicitly.
- If the spatial filter in the query is slow or flaky, download everything in a bounding box and filter with shapely post-download.
- If `work_type` or `sub_type` values differ from what the PRD expects, document the actual values in the DIARY and align the schema if needed.

---

## Prompt 4 — Parcels and assessments ingestion

**Goal:** Taxlot Parcels are loaded with current-year assessments; historical assessment data is loaded for CEID parcels if available.

**Prerequisites:** Prompt 3 complete.

---

```
Read PRD.md §4.2 (parcels and assessments) and §5.1 / §5.2 (schema).

Tasks:

1. Write `ingestion/03_parcels.py` that:
   - Downloads Multnomah County Taxlot Parcels (see PRD §4.2 URL).
   - Spatially filters to parcels intersecting the CEID polygon.
   - Creates the `parcels` table per PRD §5.1.
   - Creates a current-year row in the `assessments` table per PRD §5.2 using the attributes on the parcel feature.
   - Derives `neighborhood` via spatial join against `data/geometries/neighborhoods.geojson`.
   - Derives `in_ceid` = true for all loaded parcels (by definition in v1).
   - Computes `land_area_sqft` from the geometry.

2. Write `ingestion/04_historical_assessments.py` as a STUB:
   - It should expect CSV files in `data/historical_assessments/` with columns (parcel_id, year, assessed_value, real_market_value, land_value, improvement_value, tax_amount).
   - On run, it loads any CSVs found and appends rows to the `assessments` table (deduplicating on (parcel_id, year)).
   - If no CSVs are present, it logs "No historical assessment files found; skipping" and exits cleanly.
   - The owner will populate these CSVs manually from the MultcoPropTax workflow.
   - Target: 2-3 years of history is acceptable per PRD §4.2.

3. Update `make ingest` to run all four scripts in order.

4. Add tests verifying:
   - `parcels` table has rows, with non-null geometry.
   - `assessments` table has at least current-year rows.
   - Some parcels have `in_ceid = true`.
   - Joining `parcels` to `assessments` on parcel_id works.

Write a DIARY entry covering: parcel count in CEID, whether historical assessment CSVs were found and how many years, and any issues with the spatial join to neighborhoods (overlapping or missing neighborhood assignments for some parcels).
```

---

**Acceptance criteria:**

- `parcels` table populated with CEID parcels.
- `assessments` table populated with at least current-year data.
- Historical assessments stub runs without errors even when no CSVs are present.
- DIARY entry includes counts.

**Notes:**

- Some CEID parcels will span multiple neighborhood polygons (edge cases); pick the one with the greatest overlap area.
- Watch for parcels with null or zero assessed value — legitimate for exempt/government parcels; don't drop them silently, but note the count.
- Expect a few hundred parcels in the CEID based on its size.

---

## Prompt 5 — LODES employment ingestion

**Goal:** LODES8 employment data for Oregon is downloaded, filtered to CEID blocks, and loaded into DuckDB.

**Prerequisites:** Prompt 4 complete.

---

```
Read PRD.md §4.3 (employment, LODES) and §5.4 (employment schema).

Tasks:

1. Write `ingestion/05_employment.py` that:
   - Downloads LODES8 WAC files for Oregon, all available years (2002-most recent available; per PRD expect through ~2023).
   - File URL pattern: `https://lehd.ces.census.gov/data/lodes/LODES8/or/wac/or_wac_S000_JT00_{year}.csv.gz`
   - Parses block GEOIDs.
   - Spatially joins 2020 Census block geographies against the CEID polygon to get the set of in-CEID blocks.
   - To get 2020 block geometries, download the TIGER/Line shapefile for Oregon blocks from Census: `https://www2.census.gov/geo/tiger/TIGER2020/TABBLOCK20/tl_2020_41_tabblock20.zip`
   - For each year's WAC data, filter to in-CEID blocks and aggregate by industry sector.
   - Load into DuckDB `employment` table per PRD §5.4.
   - Industry sector column should use NAICS 2-digit sector labels (e.g., "Manufacturing") derived from the LODES sector columns (CNS01-CNS20 map to NAICS supersectors).

2. Cache downloads in `data/raw/` (gitignored) so re-runs are fast.

3. Test: `employment` table has rows across multiple years, multiple industry sectors, and all rows in the CEID set have `in_ceid = true`.

4. Update `make ingest`.

DIARY entry: total jobs in CEID for the most recent year available, breakdown by industry sector, trend since 2002 (is it up, down, flat?). Any years missing from the download.
```

---

**Acceptance criteria:**

- `employment` table populated with 15+ years of data across multiple sectors.
- CEID block count is sane (the CEID covers probably 30-80 census blocks depending on how 2020 blocks intersect it).
- DIARY entry with totals and trend observation.

**Notes:**

- LODES file names are predictable. If a year is missing, skip and log — don't fail.
- TIGER shapefiles are ~50MB; downloading once and caching is important.
- LODES CNS01-CNS20 sector mapping to NAICS supersectors is documented in the LODES tech doc. Use the standard mapping.
- 2020 blocks came online with LODES version 8; older LODES versions used 2010 or 2000 blocks. v1 uses LODES8 only, so the block set is consistent across all years.

---

## Prompt 6 — Hardcoded query endpoints and frontend shell

**Goal:** The three demo panes (map, chart, narrative) render real data from the database, driven by hardcoded queries behind the scenes. No LLM yet.

**Prerequisites:** Prompts 1-5 complete. All four tables populated.

---

```
Read PRD.md §6 (architecture), §7 (query flow), §8 (UI spec), and §10 (demo script).

This prompt builds the full UI shell with the three-pane layout from PRD §8.1, wired to a FastAPI endpoint that returns hardcoded queries. No LLM yet. This is the "known-good" reference — every subsequent question the LLM handles should produce output similar to what a hardcoded version would.

Backend tasks:

1. Add `POST /query` endpoint. For this prompt, it does NOT call an LLM. Instead, it has a small router that matches known queries:
   - If the request body includes `{"template": "permit_trends"}`, run the hardcoded SQL for demo question 1 (PRD §10).
   - Same for "av_rmv_divergence", "industrial_employment", "new_construction_types", "commercial_vs_industrial".
   - Return shape: `{"sql": "...", "columns": [...], "rows": [[...]], "result_shape": "time_series" | "spatial_points" | "spatial_polygons" | "scalar" | "table", "narrative": "..."}`
   - The narrative field is a hardcoded placeholder string for now.
   - Include the SQL in the response so the "show SQL" toggle can display it from day one.

2. Write the five hardcoded SQL queries. Commit them in `backend/app/queries.py`.

3. Add a test that calls each template and asserts non-empty results.

Frontend tasks:

4. Build the layout per PRD §8.1:
   - Header
   - Question input (not functional for free-text yet — clicking Ask with free text does nothing)
   - Suggested question chips (5 chips, each triggering a template query)
   - Map pane (MapLibre GL JS via react-map-gl)
   - Chart pane (Recharts)
   - Narrative pane (plain text)
   - Collapsible dropdowns for "Show generated SQL" (always visible per PRD §8.2) and "Show underlying data"

5. Map pane must:
   - Render a Protomaps base map (or a placeholder raster fallback if .pmtiles setup is deferred to Prompt 8).
   - Always render the CEID boundary as a highlighted polygon (fetched from `GET /geometries/ceid`).
   - Overlay query results as points, polygons, or choropleth based on `result_shape`.

6. Chart pane must:
   - Render a line chart for `time_series` results.
   - Render a bar chart for categorical results.
   - Show "no chart for this result" for scalar/table results.

7. Narrative pane must:
   - Display the `narrative` field from the response.
   - Show the SQL dropdown (collapsed by default).
   - Show the data table dropdown (collapsed by default).

8. Each chip click hits `POST /query` with the corresponding template and renders all three panes.

DO NOT implement free-text input yet — that's Prompt 7.

Acceptance test: clicking each of the 5 chips renders a real map, a real chart, and placeholder narrative text. The SQL dropdown always works and shows the executed SQL.

DIARY entry: rough performance (how long each template takes end-to-end), anything surprising in the data, any chart types that didn't render well with the default Recharts config.
```

---

**Acceptance criteria:**

- All 5 chips produce distinct, correct visualizations.
- Map always shows CEID boundary.
- "Show generated SQL" dropdown works on every chip.
- Data table dropdown works.
- Placeholder narrative text displays.

**Notes:**

- Protomaps setup may involve downloading a regional `.pmtiles` file and serving it from FastAPI. If it's finicky, defer to Prompt 8 and use a placeholder raster style with OpenStreetMap attribution.
- Recharts types for heterogeneous shapes can be tricky; use `any` for the chart data if needed, document it in TODOs.
- For the "AV vs RMV divergence" query, choosing a good color scale is design-sensitive. A diverging scale (e.g., red-to-blue around a neutral midpoint) works better than a sequential one.

---

## Prompt 7 — Ollama NL→SQL with validator

**Goal:** The free-text input is wired to Ollama. User questions get translated to SQL, validated, executed, and returned with the full pipeline working.

**Prerequisites:** Prompt 6 complete. Ollama running locally. Qwen 2.5 Coder 7B pulled.

---

```
Read PRD.md §6 (architecture), §7 (query flow), §9.1 and §9.2 (governance on SQL generation).

Tasks:

1. Write `backend/app/llm.py`:
   - Client for Ollama on localhost:11434.
   - Model: `qwen2.5-coder:7b`.
   - One function: `generate_sql(question: str, schema: dict, examples: list) -> str`.
   - System prompt includes: the full database schema (from `/schema` endpoint introspection), strict instructions to output ONLY SQL (no markdown fences, no commentary), and 8-10 few-shot examples pairing natural language questions with correct SQL for this specific schema.
   - The few-shot examples should cover: counting with GROUP BY, time series aggregation, spatial-style filters (using `in_ceid = true`), joins between permits and parcels, employment by sector and year. Write these carefully — they are the primary control on output quality.

2. Write `backend/app/validator.py`:
   - Uses `sqlglot` to parse the generated SQL.
   - Enforces:
     - Single statement only, must be SELECT (reject DDL, DML, PRAGMA, ATTACH, etc).
     - All referenced tables must be in the whitelist: {parcels, assessments, permits, employment, geographies}.
     - All referenced columns must exist in the schema (introspect from DuckDB).
     - Injects `LIMIT 10000` if no LIMIT is present.
     - Rejects queries with more than 3 joins or no WHERE clause on tables larger than 10k rows (to prevent runaway queries).
   - Returns either the cleaned SQL or a structured error.

3. Update `POST /query`:
   - If the request has `{"question": "..."}` (free text), call the LLM to generate SQL.
   - Run through validator.
   - If invalid, return: `{"sql": "...", "error": "...", "result_shape": "error"}`. NO fabricated result data. Per PRD §12, the generated SQL must be returned even on failure.
   - If valid, execute with a 10-second timeout.
   - Return results in the same shape as Prompt 6, but `narrative` is still a placeholder for now (narrative LLM is Prompt 8).

4. Frontend: the question input is now functional. Submitting either a chip or free text hits `POST /query` with the question (chips send their fixed question text too, not just the template name — this way the real path is exercised by the demo script).

5. Update the error state per PRD §8.2: when a question fails, the input retains the user's text, the map/chart/narrative show empty states (not stale data from the previous query), and a clear message explains what went wrong, with the generated SQL visible in the dropdown.

6. Write tests:
   - Validator rejects `DROP TABLE permits`.
   - Validator rejects `SELECT * FROM users` (not in whitelist).
   - Validator accepts a reasonable generated query.
   - `POST /query` with a known-good question returns non-empty results.
   - `POST /query` with a nonsense question returns an error response with the SQL visible.

Run each of the 5 demo-script questions as FREE TEXT (not chip) 10 times each. Log pass/fail in the DIARY. Any question that doesn't hit 9/10 accuracy is a problem to solve before the demo — you may need to adjust the few-shot examples or the system prompt.
```

---

**Acceptance criteria:**

- Ollama is reachable and Qwen Coder 7B is responding.
- Validator rejects malicious and malformed SQL.
- All 5 demo questions work as free text at 9/10 accuracy.
- Failures leave the input populated, panes empty, and SQL visible.
- Tests pass.

**Notes:**

- The few-shot examples are the single most important lever for quality. Err on the side of more and more specific examples.
- If the model produces SQL with code fences despite instructions, strip them in post-processing.
- Watch for the model hallucinating columns (e.g., `permit_category` when the real column is `sub_type`). This is usually fixable with clearer schema presentation in the system prompt.
- Timeouts: 10s is the PRD spec. If a query takes longer, something is probably wrong with the SQL, not with performance.

---

## Prompt 8 — Narrative generation and polish

**Goal:** The narrative pane is generated by the LLM, constrained to describe only what's in the result data. Final UI polish and demo prep.

**Prerequisites:** Prompt 7 complete.

---

```
Read PRD.md §7 (step 8: narrative generation), §9.1 (hallucination mitigations), §10 (demo script), §12 (success criteria).

Tasks:

1. Extend `backend/app/llm.py` with `generate_narrative(result: dict) -> str`:
   - Input is ONLY the query result data (columns + rows), NOT the user's original question.
   - System prompt constrains the model to:
     - Describe only what is in the result data.
     - Do not speculate about causes, policy implications, or external context.
     - Quote exact numbers from the result.
     - Keep output to 2-5 plain-prose sentences, no bullets, no markdown.
   - Use the same Qwen model for now.

2. Update `POST /query`: after successful query execution, call `generate_narrative` with the result and attach the output to the response `narrative` field.

3. Test: for each of the 5 demo questions, verify that every number in the narrative also appears in the result table. Any hallucinated number is a blocker.

4. UI polish:
   - Loading states with skeleton placeholders on all three panes (PRD §8.2).
   - Hover states on the map for permit points and parcel choropleths (show key attributes on hover).
   - Chart axis labels, legends, and tooltips are clean.
   - The suggested question chips are styled to be obviously tappable.
   - A persistent footer per PRD §9.4: "This is an exploratory tool. It describes what is in the data. It does not recommend decisions, predict the future, or establish causation. For policy decisions, verify numbers against source data."
   - A "Data sources" page or modal listing every dataset, its URL, and the ingestion date.

5. If not done in Prompt 6, set up Protomaps now:
   - Download a Portland-area `.pmtiles` extract.
   - Serve it from FastAPI at `GET /tiles/{z}/{x}/{y}.pbf`.
   - Wire MapLibre to use it as the base map.
   - Confirm no external tile calls are made at runtime (check browser network tab).

6. Run the full demo script (PRD §10) as a rehearsal. All 5 questions as free text, then the improvised 6th. Time the total. Log in DIARY.

7. Write the final DIARY entry:
   - Full demo walkthrough transcript (question → SQL → result description → narrative).
   - Anything brittle.
   - Suggested v2 priorities based on what you learned.

After this prompt, the system should be demo-ready. Verify every success criterion in PRD §12 — walk down the list.
```

---

**Acceptance criteria:**

- Every PRD §12 success criterion verifiably met.
- No external network calls at runtime (offline test: disconnect wifi, run the full demo).
- Narrative pane shows real, accurate summaries.
- Footer disclaimer is visible.
- Data sources page works.
- Demo rehearsal completed and documented.

**Notes:**

- The narrative model can still hallucinate. If a number in the narrative doesn't match the table, the prompt needs to be stricter — consider structured output (JSON with specific fields) rather than free prose.
- Protomaps setup can be its own afternoon. The `pmtiles` CLI is helpful; `pmtiles extract` generates a regional file from a planet-wide source.
- The rehearsal should be video-recorded or at least screenshot-logged in the DIARY — useful reference for anyone who later builds v2.

---

## After Prompt 8

Stop. Demo from the laptop. Don't keep building.

When the demo is done, the next prompts — not written here — are for v2 scope: adding Portland-wide data, the SOS business registry, vacancy rates, demographics, deployment. Write those as a new `PROMPTS_V2.md` when v2 is scoped.
