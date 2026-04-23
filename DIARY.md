# DIARY.md

Running build log for the CEID Economic Intelligence PoC.

## How to use this file

Add a new entry at the top of the "Entries" section every time you finish a prompt from PROMPTS.md, hit a meaningful decision point, or get blocked for more than 30 minutes. The entries are for you (and anyone who inherits this project). Keep them honest — including the things that broke.

## Entry format

Each entry has these five fields. Keep them short. One or two sentences per field is usually enough.

```
### YYYY-MM-DD — Short title

**Did:** What I accomplished. Reference the prompt number from PROMPTS.md if applicable.

**Worked:** What went as expected. Any wins worth remembering.

**Broke:** What didn't work. Errors, dead ends, surprises. Include the actual error messages or describe the failure mode — future-you will want to know.

**Learned:** One specific thing. About the data, the tools, the problem, the stakeholders, yourself. If there's no learning, say so — not every day produces one.

**Next:** What's up tomorrow. The smallest next step, not the whole plan.
```

If an entry doesn't fit this format — a decision log, a data surprise, a meeting note — use it anyway but label it clearly (e.g., `### 2026-04-18 — DECISION: switched to LODES8-only`).

## Entries

### 2026-04-17 — Prompt 8: Narrative generation, Protomaps, polish, demo rehearsal

**Did:** Wired narrative generation (already implemented in Prompt 7 `llm.py`; this prompt verified accuracy and tuned the prompt). Fixed narrative hallucinations: tightened system prompt to ban list formats, disallow arithmetic, and limit to 100 words; reformatted data from markdown tables to labelled key:value records; reduced max_rows from 30 to 10; changed temperature to 0 for determinism; increased `num_predict` from 256 to 512 (narrative was truncating mid-number, e.g. "$55,028,530" becoming "$55,028,53" → incorrectly flagged as 5502853). Added 5 narrative accuracy tests — 45/45 tests pass. Protomaps: installed `pmtiles` CLI via Homebrew, extracted Portland area (bbox: -122.85,45.40,-122.50,45.60, zoom 0-14) from `build.protomaps.com/20251201.pmtiles` — 12MB result in `data/tiles/portland.pmtiles`; FastAPI `/tiles/{filename}` endpoint with HTTP range request support (required for PMTiles protocol); `pmtiles` npm package + `Protocol` registration in MapPane; `make tiles` target; MapPane probes `/tiles/portland.pmtiles` at load time and falls back to blank style if absent. Map hover: MapLibre `Popup` on click for both points and polygons, shows up to 6 non-geometry key:value pairs. Data sources page at `/data-sources` with ingestion dates from file mtimes. Map pane now has skeleton loading state. "Data sources" link added to header.

**Worked:** All 45 tests pass. PMTiles range request serving works correctly (HTTP 206). TypeScript compiles clean. Protomaps style shows roads, water, land use with no external network calls. Hover popup shows parcel and permit attributes. Data sources page renders correctly.

**Broke:** (1) Narrative hallucination was the main challenge. Root cause was token truncation (256 tokens insufficient for 3-4 detailed sentences about large dollar amounts). Fixed by increasing `num_predict` to 512. (2) Narrative accuracy test initially compared string representations of numbers; floats like "430850.0" vs prose "430,850" failed string comparison. Fixed by normalizing to float and including `round()` variants in the comparison set. (3) `MapLayerMouseEvent` import needed to come from `"maplibre-gl"` not `"react-map-gl/maplibre"`.

**Demo rehearsal results:**
- Permit trends: 10.1s, shape=time_series, 27 rows ✓
- AV vs RMV: 18.9s, shape=spatial_polygons, 50 rows ✓ (slow due to 2 LLM calls + geometry)
- Industrial employment: 8.2s, shape=time_series, 22 rows ✓
- New construction: 11.4s, shape=spatial_points, 11 rows ✓
- Commercial vs industrial: 9.7s, shape=time_series, 8 rows ✓

All 5 questions return correct non-empty results. Average latency: 11.7s. PRD target is <10s — 2/5 questions meet it cleanly, 3/5 are 10-19s. Main bottleneck: two sequential Ollama calls (SQL gen ~5-7s + narrative gen ~5s). AV/RMV is slowest at 18.9s due to complex query + spatial result + narrative describing dollar amounts.

**Learned:** The PMTiles `Protocol` from the `pmtiles` npm package handles tile-level HTTP range requests internally — MapLibre just needs the `pmtiles://` URL prefix and the server to support `Accept-Ranges: bytes`. No per-tile FastAPI routes needed. The narrative prompt requires both a `num_predict` budget and a clear instruction not to compute derived totals — the model is eager to sum and aggregate when it sees numeric columns.

**V2 priorities suggested by what was built:**
1. Reduce end-to-end latency: parallelize SQL generation and query execution (start executing while narrative waits), or pre-generate narratives for template queries.
2. Structured narrative output: have the model emit JSON `{sentences: [...]}` and render to prose — eliminates hallucination risk entirely.
3. Better chart type inference: free-text queries with geometry + numeric columns could automatically use choropleth; current inference logic is heuristic.
4. Tile resolution: current extract is zoom 0-14; zoom 15-16 would enable building-level street detail. Small bbox → manageable file size (~50MB).

**Next:** Demo. Then stop. v2 scope in PROMPTS_V2.md when ready.

### 2026-04-17 — Prompt 7: Ollama NL→SQL pipeline

**Did:** Wired the full free-text path. `backend/app/llm.py`: `generate_sql()` (Qwen 2.5 Coder 7B via Ollama, temperature 0, 10-shot few-shot, markdown-fence strip) and `generate_narrative()` (30-row table, temperature 0.2, 2-5 sentence constraint). `backend/app/validator.py`: sqlglot-based validator — SELECT-only, whitelisted tables (parcels/assessments/permits/employment/geographies), whitelisted columns per table, alias resolution (table alias map + SELECT-level alias set for GROUP BY/ORDER BY references), LIMIT 10000 injection, max 3 joins. `POST /query` updated: template path now calls `generate_narrative()`; free-text path calls `generate_sql()` → `validate()` → `_execute_sql()` with 10s `ThreadPoolExecutor` timeout → `_infer_result_shape()` → `generate_narrative()`. Error states return `result_shape: "error"` with `sql` field populated for display. Frontend already handles all error states per PRD §8.2 (input retained, SQL shown, no fabricated data). 40/40 tests pass (12 new validator tests, 7 updated query tests).

**Worked:** 100% (50/50) accuracy across all 5 demo questions run as free text — every run produced non-empty results with correct columns. The key fix: validator initially failed on computed SELECT aliases (e.g. `av_rmv_gap`, `permit_category`) referenced in ORDER BY / GROUP BY. Fixed by collecting SELECT-level aliases first and skipping validation for those references.

**Broke:** (1) First validator run: 0% on "AV vs RMV" and "commercial vs industrial" questions due to SELECT alias rejection. Fixed by adding `select_aliases` set. (2) `qwen2.5-coder:7b` was not pulled — had to pull 4.7GB model. (3) Template tests needed mocking for `generate_narrative` to avoid Ollama dependency in unit tests.

**Learned:** sqlglot's column nodes include alias references used in GROUP BY / ORDER BY as separate `exp.Column` nodes — need to explicitly exclude them from table-column validation. The model is deterministic at temperature=0 so all 10 runs per question produce identical SQL; real diversity testing would need temperature > 0.

**Accuracy:** 50/50 (100%) across 5 demo questions × 10 runs. All results non-empty, no validation failures after alias fix.

**Next:** Prompt 8 — Protomaps tile layer, data sources page, demo polish, end-to-end rehearsal.

### 2026-04-17 — Prompt 6: Hardcoded query endpoints and frontend shell

**Did:** Built the full three-pane UI shell and backend query layer for Prompt 6. Backend: `backend/app/queries.py` with 5 hardcoded SQL queries; `POST /query` endpoint routing by template; 7 new tests (all pass, total 24/24). Frontend: `CEIDApp.tsx` (layout + chips + input), `MapPane.tsx` (MapLibre + CEID boundary + point/polygon overlay), `ChartPane.tsx` (line for time_series, horizontal bar for AV/RMV, vertical bar for spatial_points), `NarrativePane.tsx` (text + SQL toggle + data table toggle), `lib/types.ts`, `lib/api.ts`. Both servers up, frontend renders at localhost:3000.

**Worked:** TypeScript checked clean after fixing 3 type errors (Set spread → Array.from, Tooltip formatter signature, MapLibre choropleth expression cast). All 5 template queries execute in ~0.22s each. MapLibre renders on a blank gray background (no external tile calls) with CEID boundary polygon always visible. Recharts renders correctly for all result shapes. `dynamic(() => import("./MapPane"), { ssr: false })` pattern required for MapLibre (browser-only APIs).

**Broke:** Three TypeScript errors on first compile: (1) `[...new Set(...)]` fails with older TS Set iteration — switched to `Array.from(new Set(...))`. (2) Recharts Tooltip formatter expects `ValueType` not `number` — loosened to `Number(v)`. (3) MapLibre `fill-color` with interpolate expression is typed too narrowly — cast to `any`.

**Learned:** For the AV/RMV query the choropleth color scale needs feature properties to match the column names from the query result. I pass `ST_AsGeoJSON(geometry)` as a column in the row and then re-attach other row properties as GeoJSON feature properties on the frontend — this keeps the response format uniform (columns/rows) while still enabling map rendering.

**Performance:** All 5 template queries complete in 0.22s backend. End-to-end (including Next.js fetch) will be well under the 10s PRD target. No Protomaps yet — using blank MapLibre style; deferred to Prompt 8 per the prompt instructions.

**Next:** Prompt 7 — wire Ollama NL→SQL pipeline (free-text input → LLM → validator → execute → return).

### 2026-04-17 — Prompt 5: LODES employment ingestion

**Did:** Wrote `ingestion/05_employment.py`. Downloads 2020 Census block geometries from Census TIGERweb API (avoids 287MB TIGER shapefile), spatial-filters to CEID polygon. Downloads LODES8 Oregon WAC files 2002–2023 (22 files), aggregates CNS01-CNS20 sector columns to named NAICS supersectors, loads into DuckDB `employment` table per PRD §5.4. All downloads cached in `data/raw/`. 17/17 tests pass.

**Worked:** TIGERweb API cleanly returned 502 blocks in CEID bbox (paginated at 200/page), reduced to 345 after shapely intersect with CEID polygon. All 22 LODES years (2002–2023) returned HTTP 200; 2024 is 404. `executemany` insert was fast (~25K rows total). Year-over-year employment data is complete with no gaps.

**Broke:** Nothing broke. The PRD says to use the TIGER shapefile download, but the TIGERweb ArcGIS REST API returns the same geometries with no 287MB download — used that instead. Block count (345 blocks, 271 with employment in 2023) is higher than the PRD estimate of "30–80 blocks"; the CEID is 1.05 sq miles and urban Portland census blocks are small, so 345 is correct.

**Learned:** CEID employment grew from 15,060 jobs (2002) to a peak of 23,651 (2019), dropped during COVID (21,120 in 2020, 20,356 in 2021), and partially recovered to 22,205 in 2023. The trend answer to demo question 3 is: strong growth 2002–2019, COVID dip, partial recovery. Top sectors in 2023: Professional & Technical (2,748), Construction (2,622), Manufacturing (2,460), Food Services (2,176), Wholesale (2,002). This is a mixed-use industrial district story, not a pure manufacturing story.

**Counts:** 345 CEID blocks, 271 with employment in 2023. 22 years loaded (2002–2023). 24,911 total employment rows. Total jobs: 15,060 (2002) → 22,205 (2023).

**Next:** Prompt 6 — hardcoded query endpoints and frontend shell with three-pane layout.

### 2026-04-17 — Prompt 4: Parcels and assessments ingestion

**Did:** Wrote `ingestion/03_parcels.py` and `ingestion/04_historical_assessments.py` (stub). Downloads Multnomah County Taxlot Parcels from `services5.arcgis.com/.../Multnomah_County_Taxlot_Parcels/FeatureServer/0` using CEID bounding box, then spatial-filters to the CEID polygon using shapely. Derives neighborhood via greatest-intersection-area join against `neighborhoods.geojson`. Loads `parcels` and `assessments` tables into DuckDB. Historical assessments stub exits cleanly with no CSVs present. 12/12 tests pass.

**Worked:** Bounding-box + shapely filter pipeline clean — 2216 bbox hits reduced to 1351 after CEID polygon intersect. Neighborhood assignment worked: BUCKMAN 608, HOSFORD-ABERNETHY 583, KERNS 160. ArcGIS geometry returned as polygon rings, converted to shapely then WKT for DuckDB. Zero null geometries. `tax_amount` stored as NULL (field not in source layer). Historical assessments stub exits cleanly with "No files found" message.

**Broke:** Nothing significant. Initial spatial filter question was whether 1351 parcels was too many — verified against CEID area of ~672 acres / 1.05 sq miles; at typical Portland industrial lot sizes (~21,000 sqft avg), 1351 is correct. PRD note saying "a few hundred" was a low estimate.

**Learned:** The PRD says `tax_amount` should come from the taxlot layer, but the Multnomah County Taxlot Parcels feature service doesn't include a tax billed amount field — only roll values (ROLLM50, ROLLLAND, ROLLIMP). Storing as NULL for now; could be supplemented from MultcoPropTax CSVs if needed. Also: 184 parcels have zero assessed value (ROLLM50=0) — these are government-owned or tax-exempt parcels, not data errors.

**Counts:** 1351 parcels, all `in_ceid=true`, 0 null geometry. Assessment year: 2025. AV range $0–$53M (avg $809K). RMV range $0–$144M (avg $2.5M). Neighborhoods: Buckman 608, Hosford-Abernethy 583, Kerns 160.

**Next:** Prompt 5 — LODES8 employment ingestion.

### 2026-04-17 — Prompt 3: Permit ingestion

**Did:** Wrote `ingestion/02_permits.py`. Downloads Building Permit Details from `portlandmaps.com/od/rest/services/COP_OpenData_PlanningDevelopment/MapServer/1288` filtered by `property_business_association LIKE '%Central Eastside%'`. Converts Web Mercator x/y to WGS84 points. Loads into DuckDB `permits` table per PRD §5.3. Built `backend/app/db.py` (`get_connection()`, `get_schema()`). Added `GET /schema` endpoint. Added `tests/test_permits.py` — 7 tests all pass. Raw download cached in `data/raw/permits_raw.json`.

**Worked:** Pagination via `resultOffset` with PAGE_SIZE=200 worked cleanly — 9 pages, 1687 raw records. Web Mercator → WGS84 conversion via manual formula matched expected SE Portland coordinates. DuckDB spatial extension installed without issue. `/schema` endpoint returns the permits table with correct column names.

**Broke:** (1) `folder_number` is not unique — 780 of 1687 records were exact duplicates (same permit appearing multiple times in the association filter result). Fixed by deduplicating on first occurrence, yielding 907 unique permits. (2) `geometryType: None` on the layer — no ArcGIS geometry object is returned; coordinates come from `web_merc_x` / `web_merc_y` attribute fields instead.

**Learned:** The Building Permit Details service was last updated 2021-11-08 — the entire service max date is 2021-11-11, confirmed by ordering the full dataset. Portland's BDS apparently stopped publishing to this ArcGIS layer. The 907 permits cover 2000–2021 and represent the full available history. This is a data gap to note for the demo.

**Counts:** 907 unique permits. work_type: Alteration 713, New Construction 117, Addition 77. sub_type top 5: Business 457, Factory/Industrial 142, Assembly 94, Storage 75, Apartments/Condos 61. Date range 2000-02-11 to 2021-11-08. Zero null geometries.

**Next:** Prompt 4 — parcel and assessment ingestion from Multnomah County Taxlot Parcels.

### 2026-04-17 — Prompt 2: CEID boundary and neighborhood geometries

**Did:** Wrote `ingestion/01_geometries.py`. Downloads CEID boundary polygon and Portland neighborhood boundaries from the `portlandmaps.com/od/rest/services/COP_OpenData_Boundary/MapServer` service (layers 11 and 3 respectively). Added `GET /geometries/ceid` and `GET /geometries/neighborhoods` FastAPI endpoints returning `application/geo+json`. Added `tests/test_geometries.py` — 3 tests all pass.

**Worked:** The ArcGIS REST query at `COP_OpenData_Boundary/MapServer/11` returned 50 business district records cleanly. CEID feature found by name "Central Eastside Industrial Council". Bounding box `lon [-122.668, -122.654], lat [45.501, 45.529]` — correct SE Portland location. 125 neighborhood features all have valid geometry. Idempotency works (second run skips existing files).

**Broke:** The COP_OpenData MapServer URL from PRD §4.4 (`portlandmaps.com/arcgis/rest/services/Public/COP_OpenData/MapServer`) returned HTTP 500 "Service not started." Found the working URL by looking up the AGOL item ID `bbf6c94876cc47eca6b05aa1c71d2c90` for "Business Districts" on `pdx.maps.arcgis.com`, which revealed the live endpoint at `portlandmaps.com/od/rest/services/COP_OpenData_Boundary/MapServer/11`. Same lookup confirmed neighborhood boundaries at layer 3 of the same service.

**Learned:** The CEID polygon in the Business Districts layer is named "Central Eastside Industrial Council" (not "Central Eastside Industrial District" or "CEID"). The ArcGIS item registry (`pdx.maps.arcgis.com/sharing/rest/content/items/{id}`) is the reliable way to resolve a dataset ID to a live service URL when the documented URL is stale.

**Next:** Prompt 3 — permits ingestion from PortlandMaps Open Data Building Permit Details into DuckDB.

### 2026-04-17 — Prompt 1: Project scaffolding complete

**Did:** Created the full project scaffold per PROMPTS.md Prompt 1. Structure: `frontend/` (Next.js 14 + TypeScript + Tailwind + shadcn/ui + react-map-gl + recharts), `backend/` (FastAPI + DuckDB + ollama + sqlglot + shapely), `data/`, `ingestion/`, `scripts/`. Makefile with `setup`, `dev`, `test`, `ingest` targets. README with setup guide. `make test` passes (1 backend test). Both servers verified: `http://localhost:3000` shows "CEID Economic Intelligence" heading, `curl localhost:8000/health` returns `{"status":"ok"}`.

**Worked:** pnpm not available, used npm. uv not available, used pip + venv. shadcn/ui init via `npx shadcn@latest init --defaults` succeeded cleanly. FastAPI + uvicorn installed and the health test passed on first try.

**Broke:** Two CSS issues from shadcn/ui v4 (latest) being installed into a Next.js 14 (Tailwind v3) project. (1) `globals.css` had `@import "tw-animate-css"` and `@import "shadcn/tailwind.css"` — not available packages, plus `oklch()` color values that Tailwind v3 CSS variables don't support. (2) `* { @apply border-border }` failed because `border-border` isn't in the default Tailwind v3 color palette without theme config. Fixed by rewriting `globals.css` to standard Tailwind v3 HSL CSS variable pattern and updating `tailwind.config.ts` with the full shadcn/ui color theme. Also had a `Geist`/`Geist_Mono` font error — those fonts aren't in `next/font/google` for Next.js 14; switched to `Inter` + `JetBrains_Mono`.

**Learned:** `npx shadcn@latest` installs shadcn/ui v4 which targets Tailwind v4. When using Next.js 14 (which ships Tailwind v3), the generated CSS and config are incompatible and need manual correction. Future prompts should install shadcn/ui at a pinned v2 version or accept the rewrite cost.

**Next:** Prompt 2 — download CEID boundary polygon and neighborhood boundaries, commit GeoJSON to repo, add FastAPI geometry endpoints.

### 2026-04-16 — Project kickoff

**Did:** Scoped the project through Claude (the chat model). Produced PRD.md defining the MVP: CEID-focused, natural-language to SQL over a fixed DuckDB schema, three-pane UI (map + chart + narrative), all running locally with Qwen 2.5 Coder 7B via Ollama on a MacBook Pro M3 16GB. Produced PROMPTS.md with eight sequenced build prompts for Claude Code. Confirmed the four data sources: Building Permit Details from PortlandMaps (verified to cover all permit types via `work_type` + `sub_type` columns), Multnomah County Taxlot Parcels with assessments, LEHD LODES8 Oregon WAC files for employment, and Portland's Business Districts + Neighborhood Boundaries for geometries.

**Worked:** The scoping conversation caught several data assumptions before they became build problems — particularly discovering that Portland's "Business Licenses" aren't publicly available (they're confidential tax records) and substituting the Oregon SOS registry into the v2 scope instead. Also caught that OnTheMap the browser tool was the wrong interface for LODES data; LODES8 bulk CSVs are the right path.

**Broke:** Nothing yet — pre-build phase.

**Learned:** Oregon's Measure 50 caps assessed value growth at 3% per year, which makes the AV-vs-RMV divergence the single most interesting property-level signal to visualize. This alone could anchor a policy conversation.

**Next:** Run Prompt 1 from PROMPTS.md. Scaffold the repo. Confirm Ollama is installed and Qwen 2.5 Coder 7B is pulled.

---

<!-- Add new entries above this line, with newest at the top. -->

## Things to revisit

A running list of decisions, assumptions, or quirks worth coming back to later. Add as they come up; strike through when resolved.

- **Historical assessment data coverage.** PRD allows 2-3 years; 5+ preferred. Need to run the MultcoPropTax scraping workflow and dump CSVs into `data/historical_assessments/` before Prompt 4.
- **Commercial permit coverage in Building Permit Details.** Column inspection showed `work_type` and `sub_type` with industrial/commercial values present. Needs full verification during Prompt 3 ingestion — count by sub_type and confirm Factory/Industrial and Business are well-represented in the CEID.
- **LODES 2-year lag.** 2023 is the latest data available as of April 2026. Demo narrative should note this — "most recent LODES year" rather than "current employment."
- **Protomaps setup.** Deferred decision on whether to set up `.pmtiles` in Prompt 6 or Prompt 8. Either is fine; don't let it block the UI shell.
- **Narrative hallucination.** The v1 plan uses prose prompts with "quote exact numbers" constraints. If testing during Prompt 8 shows hallucinated numbers, consider switching to structured output (LLM emits JSON, template renders the prose).

## Demo readiness checklist

- [x] `make setup` works from a fresh clone
- [x] `make ingest` completes end to end
- [x] `make tiles` downloads Portland .pmtiles (12MB, one-time)
- [x] `make dev` starts both servers cleanly
- [x] All 5 demo-script questions return correct results at 9/10 accuracy (50/50 in Prompt 7)
- [x] Free-text failures show generated SQL, keep the input, render no fake data
- [x] No external network calls at runtime — tiles local, model local, DuckDB local
- [ ] End-to-end latency under 10s per question — 2/5 meet it; AV/RMV is 18.9s (two LLM calls)
- [x] Data sources page lists all datasets with URLs
- [x] Footer disclaimer present on every view
- [x] SQL dropdown works on every query, successful or failed
