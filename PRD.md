# CEID Economic Intelligence — Proof of Concept

**Status:** Draft v1
**Owner:** (you)
**Last updated:** 2026-04-16

---

## 1. Overview and Goal

Portland's economic data is fragmented across agencies, datasets, and timeframes. There is no single trusted source of truth for the indicators that matter to planning, policy, and development decisions. City staff and decision-makers often react to economic conditions after they've been reported in the press, rather than understanding them as they emerge.

This project is a proof of concept for a natural-language economic intelligence tool focused on the **Central Eastside Industrial District (CEID)**. A user types a research question — for example, *"How has industrial permit activity in the CEID changed since 2015?"* — and the system returns three artifacts:

1. **A map** showing the spatial dimension of the answer.
2. **A chart** showing the temporal dimension.
3. **A brief narrative** describing what the data shows, in plain language.

The tool runs entirely on a local machine with no external API calls. All data is pre-ingested from open sources. The language model that translates questions into SQL and narrates results is an open-source model served via Ollama.

**The goal of v1 is not a production tool.** It is a demonstration that a local, privacy-preserving, open-data-driven economic intelligence pipeline can answer real policy questions, fast enough to be useful in a meeting. A core part of the demonstration is that the entire pipeline — including the language model — runs on a single MacBook Pro M3 (16GB), with no external API calls at runtime. Success looks like: a mayor or planning director can sit down for three minutes, ask three questions, and come away having learned something they didn't know, with the full system running on the laptop in front of them.

---

## 2. Users and Use Cases

**Primary users (v1 demo audience):**

- Planning and policy staff at the City of Portland
- Economic development teams (e.g., Prosper Portland)
- City leadership (Mayor, council offices)
- Enhanced Services District boards (Central Eastside Together)

**Secondary users (future):**

- Developers, brokers, and the business community
- Neighborhood associations and advocacy groups
- Researchers and journalists

**Example questions the v1 system should answer well:**

1. How has building permit activity in the CEID changed over the last 10 years, broken down by work type?
2. How has industrial employment in the CEID changed since 2002?
3. Which parcels in the CEID have seen the largest divergence between assessed value and real market value?
4. What kinds of new construction are happening in the CEID right now, and where?
5. Has the mix of commercial vs. industrial permits shifted since 2018?

These five questions are the **demo script**. They should all work reliably before the demo. See §10.

---

## 3. MVP Scope

### In scope for v1

- **Geography:** CEID only. Boundary per Portland City Code 6.06.310, ingested from the Portland Business Districts feature layer.
- **Interaction model:** Semi-open natural language. User types a question; an LLM translates it to SQL against a fixed, whitelisted schema. The query executes; results render as map + chart + narrative.
- **Data sources:** Permits, parcels + assessments, LEHD employment, geometries. See §4.
- **Tech stack:** Next.js 14 + TypeScript + Tailwind + shadcn/ui frontend; MapLibre GL JS via react-map-gl for the map; Recharts for charts; Python FastAPI sidecar backend; DuckDB for storage and query; Ollama + Qwen 2.5 Coder 7B for NL→SQL and narrative generation; Protomaps (self-hosted `.pmtiles`) for base map tiles.
- **Runs on:** A single Apple Silicon Mac, locally. No cloud, no external API calls at runtime.
- **UI:** Single-page layout. Question input at top. Three panes below (map, chart, narrative). A "show SQL" toggle for transparency. A sidebar of suggested questions.

### Out of scope for v1 (documented in §11 as v2+ work)

- Portland-wide scope
- Oregon Secretary of State business registry (business formation signal)
- Vacancy and lease rates from brokerage quarterly reports
- American Community Survey demographics
- Freight and transportation data
- User authentication, deployment, multi-user concurrency
- Real-time data updates (v1 is a static snapshot)
- Saved queries, user accounts, query history across sessions
- Predictive or forecasting features
- Fully agentic multi-step research

---

## 4. Data Sources

Every source listed here must have a working ingestion script committed to the repo. Scripts must be parameterized by the CEID boundary polygon so that scaling to a different geography is a config change, not a rewrite.

### 4.1 Building permits — Portland BDS (PortlandMaps Open Data)

- **Dataset:** Building Permit Details
- **URL:** `https://gis-pdx.opendata.arcgis.com/datasets/PDX::building-permit-details`
- **Coverage confirmed:** All permit types (residential, commercial, industrial). The dataset includes a `work_type` column (Addition, Alteration, New Construction) and a `sub_type` column (Single Family Dwelling, Business, Factory/Industrial, Mercantile, Apartments/Condos, Conversion, Garage/Carport, etc.).
- **Format:** CSV, GeoJSON, Shapefile via ArcGIS Hub; also ArcGIS REST query API.
- **Ingestion strategy:** One-time bulk download, spatial filter to CEID polygon, load into DuckDB.
- **Supplementary datasets (use if needed):**
  - Residential Building Permits — `https://gis-pdx.opendata.arcgis.com/datasets/residential-building-permits`
  - Residential Demolition Permits — `https://gis-pdx.opendata.arcgis.com/datasets/residential-demolition-permits`
- **Known limitations:**
  - "Issue date" vs. "application date" vs. "final date" are different fields with different semantics. Pick one consistently; the schema documents which.
  - Valuation is self-reported by applicants and noisy at the low end.
  - Some records have null geometry and must be dropped or address-geocoded.
  - BDS transitioned from a legacy TRACS system to AMANDA; older records may have different field coverage.

### 4.2 Parcels and assessments — Multnomah County Open Data

- **Dataset:** Taxlot Parcels
- **URL:** `https://gis-multco.opendata.arcgis.com/datasets/10bbca2553634733ba59634bffcfdeb2_0`
- **Coverage:** Current-year parcel polygons with assessment attributes (assessed value, real market value, land value, improvement value, tax amount).
- **Format:** GeoJSON, Shapefile.
- **Ingestion strategy:** One-time bulk download, spatial filter to CEID, load into DuckDB as two joined tables: `parcels` (geometry, parcel ID, address) and `assessments` (parcel ID, year, AV, RMV, land value, improvement value, tax amount).
- **Historical assessment data:** Current-year values come with the parcel layer. Multi-year history for CEID parcels to be obtained via the existing MultcoPropTax scraping workflow the owner already runs. v1 target: 2–3 years of historical AV/RMV for the CEID parcel set is acceptable; 5+ years is preferred if time allows. The AV-vs-RMV divergence story is visible even in a short window.
- **Key visualization:** AV vs. RMV divergence. Oregon's Measure 50 caps AV growth at 3% per year, so the two values can diverge dramatically over time — showing both tells a richer story about speculation vs. tax burden.

### 4.3 Employment — LEHD LODES8

- **Dataset:** LODES8 Workplace Area Characteristics (WAC), Oregon state files
- **URL:** `https://lehd.ces.census.gov/data/lodes/`
- **Coverage:** Employment by 2020 Census block by year, 2002–2023, with breakdown by NAICS industry sector.
- **Format:** Gzipped CSVs, one file per state per year per dataset type.
- **Ingestion strategy:** Programmatic download of Oregon WAC files for all available years. Spatial join 2020 Census blocks against the CEID polygon to select blocks of interest. Load into DuckDB as `employment` table with columns (year, block_geoid, industry_sector, total_jobs, [demographic breakdowns]).
- **Known limitations:**
  - Two-year reporting lag. As of 2026, 2023 is the latest year available.
  - Only counts jobs covered by state unemployment insurance. Gig workers, contractors, and many self-employed are not captured.
  - Federal employment inclusion rules changed in 2010, creating a methodology discontinuity in the full time series.
  - 2020 Census blocks don't align with earlier vintages; LODES versions 5, 7, and 8 use different block geographies. v1 uses LODES8 only.

### 4.4 CEID boundary polygon

- **Source:** Business Districts feature layer in Portland's `COP_OpenData` MapServer
- **URL:** `https://www.portlandmaps.com/arcgis/rest/services/Public/COP_OpenData/MapServer` — Business Districts layer
- **Query:** Filter by name attribute to isolate the Central Eastside polygon.
- **Legal definition (for reference):** Portland City Code 6.06.310 — north of I-84, south of SE Division, east of Willamette River, west of SE 12th Avenue (with specific inclusions/exclusions along the edges).
- **Usage:** This single polygon drives spatial filtering for every other dataset. Commit the exported GeoJSON to the repo so the demo has no runtime dependency on ArcGIS services.

### 4.5 Neighborhood boundaries

- **Dataset:** Neighborhood Boundaries
- **URL:** `https://gis-pdx.opendata.arcgis.com/datasets/1e95d9b9076742ed9a71de0535ac255c`
- **Usage:** Reference layer on the map for spatial context. Also enables "neighborhood" as a queryable dimension if the user asks questions like "compare permit activity between Buckman and Hosford-Abernethy" (both partially overlap the CEID).

### 4.6 Base map tiles

- **Source:** Protomaps — self-hosted `.pmtiles` extract covering the Portland metro area.
- **URL:** `https://protomaps.com/` — generate and download a regional extract.
- **Usage:** Served statically from the FastAPI backend. No external tile API calls at runtime.

---

## 5. Data Schema

DuckDB single-file database at `data/ceid.duckdb`. All tables are read-only at query time. The schema is the contract the LLM's generated SQL must conform to; the query validator enforces that only these tables and columns are referenced.

### 5.1 `parcels`

| Column              | Type      | Notes                                                  |
| ------------------- | --------- | ------------------------------------------------------ |
| `parcel_id`         | VARCHAR   | Primary key. Multnomah County property ID.             |
| `address`           | VARCHAR   | Situs address, as published.                           |
| `neighborhood`      | VARCHAR   | Derived via spatial join to neighborhood boundaries.   |
| `in_ceid`           | BOOLEAN   | True if parcel intersects CEID polygon.                |
| `geometry`          | GEOMETRY  | Parcel polygon, EPSG:4326.                             |
| `land_area_sqft`    | DOUBLE    | Computed from geometry.                                |

### 5.2 `assessments`

| Column                | Type    | Notes                                                |
| --------------------- | ------- | ---------------------------------------------------- |
| `parcel_id`           | VARCHAR | Foreign key to `parcels`.                            |
| `year`                | INTEGER | Assessment year.                                     |
| `assessed_value`      | DOUBLE  | Measure 50 capped AV.                                |
| `real_market_value`   | DOUBLE  | Market RMV.                                          |
| `land_value`          | DOUBLE  | RMV land portion.                                    |
| `improvement_value`   | DOUBLE  | RMV improvements portion.                            |
| `tax_amount`          | DOUBLE  | Total property tax billed.                           |

Grain: one row per parcel per year. Primary key: (`parcel_id`, `year`).

### 5.3 `permits`

| Column             | Type      | Notes                                                 |
| ------------------ | --------- | ----------------------------------------------------- |
| `permit_number`    | VARCHAR   | Primary key.                                          |
| `parcel_id`        | VARCHAR   | Foreign key; may be null if geocoding failed.         |
| `issue_date`       | DATE      | Canonical date field for time-series queries.         |
| `application_date` | DATE      | When the permit application was filed.                |
| `final_date`       | DATE      | When the permit was finalized/closed; may be null.    |
| `work_type`        | VARCHAR   | Addition, Alteration, New Construction, Demolition.   |
| `sub_type`         | VARCHAR   | Factory/Industrial, Business, Mercantile, etc.        |
| `work_description` | VARCHAR   | Free-text applicant description.                      |
| `valuation`        | DOUBLE    | Applicant-declared construction value.                |
| `status`           | VARCHAR   | Permit workflow status.                               |
| `address`          | VARCHAR   | Permit-record address.                                |
| `geometry`         | GEOMETRY  | Point geometry (taxlot centroid or geocoded).         |

### 5.4 `employment`

| Column             | Type    | Notes                                                 |
| ------------------ | ------- | ----------------------------------------------------- |
| `block_geoid`      | VARCHAR | 2020 Census block GEOID.                              |
| `year`             | INTEGER | 2002–2023.                                            |
| `industry_sector`  | VARCHAR | NAICS 2-digit sector name (e.g., "Manufacturing").    |
| `total_jobs`       | INTEGER | Total workplace jobs in block.                        |
| `in_ceid`          | BOOLEAN | True if block intersects CEID polygon.                |

Grain: one row per block per year per industry sector.

### 5.5 `geographies`

Reference table holding named polygons for query convenience.

| Column       | Type     | Notes                                          |
| ------------ | -------- | ---------------------------------------------- |
| `name`       | VARCHAR  | E.g., "CEID", "Buckman", "Hosford-Abernethy".  |
| `type`       | VARCHAR  | "district", "neighborhood".                    |
| `geometry`   | GEOMETRY | EPSG:4326 polygon.                             |

---

## 6. Architecture

### 6.1 High-level component diagram

```
┌────────────────────────────────────────────────────────┐
│ Browser                                                │
│ ┌──────────────────────────────────────────────────┐   │
│ │ Next.js app (TypeScript + Tailwind + shadcn/ui)  │   │
│ │  - Question input                                │   │
│ │  - MapLibre GL JS via react-map-gl               │   │
│ │  - Recharts line/bar charts                      │   │
│ │  - Narrative pane + SQL inspector toggle         │   │
│ └──────────────────────────────────────────────────┘   │
└────────────────────┬───────────────────────────────────┘
                     │ HTTP (localhost)
┌────────────────────▼───────────────────────────────────┐
│ Next.js API routes (thin proxy)                        │
│  - /api/query                                          │
│  - /api/schema                                         │
│  - /api/geometries/:layer                              │
└────────────────────┬───────────────────────────────────┘
                     │ HTTP (localhost:8000)
┌────────────────────▼───────────────────────────────────┐
│ FastAPI backend (Python)                               │
│  - POST /query: NL → SQL → validate → execute →        │
│                 summarize → return                     │
│  - GET /schema: emits whitelisted schema for UI        │
│  - GET /geometries/{layer}: serves static GeoJSON      │
│  - GET /tiles/{z}/{x}/{y}.pbf: serves .pmtiles         │
└────────┬────────────────┬──────────────────────┬───────┘
         │                │                      │
    ┌────▼─────┐   ┌──────▼──────┐      ┌────────▼────────┐
    │ DuckDB   │   │ Ollama      │      │ Protomaps       │
    │ (file)   │   │ (localhost) │      │ .pmtiles file   │
    │          │   │ Qwen 2.5    │      │                 │
    │          │   │ Coder 7B    │      │                 │
    └──────────┘   └─────────────┘      └─────────────────┘
```

### 6.2 Key architectural decisions and their rationale

- **DuckDB over Postgres.** For CEID-scale data and a laptop demo, DuckDB is faster for analytical queries, requires no running server, and ships as a single file that can be committed to the repo. If this project scales to Portland-wide and multi-user, the SQL is portable to Postgres+PostGIS in v2.
- **FastAPI sidecar over all-TypeScript backend.** Keeps the DuckDB and Ollama integration in Python, which has the better ecosystem for data work, while letting the frontend be a modern web app. Clean process boundary makes both sides independently testable.
- **Qwen 2.5 Coder 7B over a general model.** Purpose-built for code and SQL generation. Competent on NL→SQL for a constrained schema. Runs comfortably on Apple Silicon in 16GB.
- **Protomaps over hosted map tiles.** Preserves the "no external API calls at runtime" constraint. One-time download, static file serving, offline-capable.
- **Recharts over Plotly.** More React-native, better Tailwind integration, sufficient for the chart types v1 needs (line, bar, grouped bar).
- **shadcn/ui for components.** Avoids hand-rolling buttons, dialogs, inputs. Stays on Tailwind.

---

## 7. Query Flow

1. **User submits a question** via the input box.
2. **Frontend calls `POST /api/query`** with the question text.
3. **FastAPI receives the question.** It loads the schema and few-shot examples into a system prompt, and asks Ollama (Qwen 2.5 Coder 7B) to generate SQL against the whitelisted schema.
4. **SQL validator inspects the generated query.** Using `sqlglot`:
   - Must be a single `SELECT` statement. No DDL, no DML, no PRAGMA, no ATTACH.
   - Every referenced table and column must appear in the whitelist.
   - Injects a `LIMIT 10000` if none is present.
   - Rejects queries with cross-joins on large tables without filters.
5. **If validation fails,** the response returns the error and the generated SQL, and the UI shows a "couldn't parse that question" state with the raw SQL visible for debugging.
6. **If validation passes,** DuckDB executes the query in read-only mode with a 10-second timeout.
7. **Results are returned to the caller as structured JSON:** columns, rows, and inferred result shape (`time_series`, `spatial_points`, `spatial_polygons`, `scalar`, `table`).
8. **A second LLM call generates the narrative summary.** The prompt constrains the model to describe only what is in the result data, quote exact numbers from the result, and refrain from speculation about causes.
9. **Frontend renders three panes** based on result shape. Map renders any geometries; chart renders time-series numerics; narrative renders the summary. Raw data table is always available behind a toggle.

---

## 8. UI Specification

### 8.1 Layout

```
┌──────────────────────────────────────────────────────────┐
│ Header: "CEID Economic Intelligence"        [settings]   │
├──────────────────────────────────────────────────────────┤
│ Question input                                           │
│ [______________________________________________] [Ask]   │
│ Suggested: "Permit trends" "AV vs RMV" "Employment" ...  │
├─────────────────────────────────┬────────────────────────┤
│                                 │                        │
│ Map pane                        │ Chart pane             │
│ (MapLibre + CEID boundary)      │ (Recharts)             │
│                                 │                        │
│                                 │                        │
├─────────────────────────────────┴────────────────────────┤
│ Narrative pane                                           │
│ [Plain-language summary, 3-5 sentences]                  │
│                                                          │
│ ▸ Show underlying data  ▸ Show generated SQL             │
└──────────────────────────────────────────────────────────┘
```

### 8.2 Component requirements

- **Suggested questions:** 5 chips below the input, each corresponding to one of the demo-script questions in §2. Clicking a chip populates the input and submits. Chips are a convenience, not a restriction — the input accepts free-text questions. Testing how well the local model handles unanticipated phrasings is an explicit goal of the demo.
- **Map pane:** CEID boundary always rendered. Query results overlay as points (permits), choropleth (parcel-level values), or highlighted polygons (district-level results).
- **Chart pane:** Defaults to line chart for time-series results, bar chart for categorical breakdowns. Chart type auto-selected by result shape; user can override via a dropdown.
- **Narrative pane:** Plain prose, no markdown formatting, no bullet lists. Between 2 and 5 sentences. Numbers in the narrative must be present in the underlying result table.
- **Transparency controls:**
  - *Show underlying data:* Expands a table showing the full query result.
  - *Show generated SQL:* Expands a code block with the LLM's generated SQL. Non-technical users can ignore; technical users can verify.
- **Loading state:** The "Ask" button shows a spinner. The three panes show skeleton placeholders. Total end-to-end latency target: under 10 seconds for the demo-script questions.
- **Error state:** If the LLM produces invalid SQL, the UI says "I couldn't translate that question into a query" and shows the generated SQL for inspection. No fake results.

---

## 9. Governance and Risk Mitigations

This tool informs policy decisions. It will be wrong sometimes. The design must make it safe to be wrong.

### 9.1 Hallucination in the narrative layer

This is the highest-risk failure mode. A 7B local model can plausibly invent a trend or misread a table.

**Mitigations:**

- The narrative LLM call sees only the result data (a small JSON table), not the user's question or any external context. This prevents it from importing prior knowledge.
- The narrative prompt explicitly constrains: "Describe only what is shown in this data. Do not speculate about causes. Quote numbers directly from the result."
- The underlying data table is always visible (one click) next to the narrative. Any user can verify.
- Before the demo, every question in the demo script is tested repeatedly (at least 10 times) to confirm the narrative is consistent and accurate. Questions that fail this test are removed from the suggested-questions list.

### 9.2 Invalid or dangerous SQL

**Mitigations:**

- `sqlglot`-based validator rejects anything that isn't a `SELECT` against whitelisted tables and columns.
- DuckDB runs in read-only mode.
- All queries have a 10-second execution timeout.
- `LIMIT 10000` is injected if absent.

### 9.3 Provenance and interpretability

- The generated SQL is always viewable via the toggle.
- Every chart and map displays the data source(s) by name.
- The narrative cites specific numbers that appear in the result table.
- A "data sources" page in the UI lists every dataset, its URL, its date of ingestion, and known limitations (from §4).

### 9.4 What the tool is not

The UI contains a persistent footer note: *"This is an exploratory tool. It describes what is in the data. It does not recommend decisions, predict the future, or establish causation. For policy decisions, verify numbers against source data."*

### 9.5 Equity considerations

The tool makes it easy to ask some questions and harder to ask others, which shapes what questions get asked. v1's data shape biases toward "development activity" questions and away from "displacement" or "community harm" questions, because the ingested sources lean toward property and employment rather than demographic change. The PRD acknowledges this; v2 adds ACS demographics to broaden the question space.

### 9.6 Privacy

All ingested data is public and aggregate-level. No personally identifiable information is in the system. Parcel ownership names are not ingested even though they're public record; they aren't needed for v1 analysis and their absence reduces misuse surface area.

---

## 10. Demo Script

The demo runs exactly these five questions, in this order. Each has been tested and produces consistent, accurate results.

1. **"How has building permit activity in the CEID changed over the last 10 years, broken down by work type?"**
   - Expected result: line chart by year, stacked or grouped by `work_type`. Map highlights CEID boundary.

2. **"Which parcels in the CEID have the largest divergence between assessed value and real market value?"**
   - Expected result: parcel-level choropleth on the map colored by (RMV – AV) ratio. Chart shows top 10 parcels as a bar chart. Narrative notes Measure 50 context.

3. **"How has industrial employment in the CEID changed since 2002?"**
   - Expected result: line chart of Manufacturing + related NAICS sectors, 2002–2023. Map shows census blocks within CEID colored by most recent year's employment.

4. **"What kinds of new construction have been permitted in the CEID in the last 3 years?"**
   - Expected result: map of permit points colored by `sub_type`. Bar chart of permit count by `sub_type` for 2023–2025.

5. **"Has the mix of commercial vs. industrial permits shifted since 2018?"**
   - Expected result: grouped line chart of Business + Mercantile vs. Factory/Industrial permit counts by year. Map highlights CEID. Narrative notes the trend direction.

A sixth question is held in reserve in case the demo audience asks for something improvised: "Show me all new apartment permits in the CEID since 2020."

---

## 11. Out of Scope / v2+ Work

Tracked for later, explicitly not in v1:

- **Portland-wide scope.** v1 ingestion scripts are parameterized by polygon; scaling is a config change plus re-running ETL.
- **Oregon Secretary of State business registry.** Business formation time series at the address level. Requires address matching to parcels.
- **Vacancy and lease rates from brokerage quarterly reports.** Kidder Mathews, CBRE, JLL, Colliers. Manual PDF extraction, submarket-level granularity, sourcing ambiguity.
- **American Community Survey demographics.** Tract-level population, income, commute patterns. Enables displacement-related and equity questions.
- **Freight and transportation data.** PBOT, ODOT, Metro RLIS. Directly relevant to CEID but opens a different analytical mode.
- **BLS QCEW.** County-level employment; duplicative with LODES at the geography v1 cares about.
- **Multi-user deployment.** Auth, session management, hosted infrastructure. Consider Postgres migration if this happens.
- **Saved queries and history.** Users return and see past work.
- **Report export.** Downloadable PDF or DOCX of a question + map + chart + narrative.
- **Predictive features.** Forecasting, anomaly detection, "what's unusual this month."

---

## 12. Success Criteria

The v1 demo is successful if all of the following are true at demo time:

- The five demo-script questions in §10 return correct, consistent answers on at least 9 of 10 runs each.
- The system accepts arbitrary free-text questions (not just suggested chips). When a free-text question cannot be answered — because the LLM produced invalid SQL, referenced non-existent columns, or the query timed out — the system: (a) displays the generated SQL for inspection, (b) leaves the user's question in the input box so they can refine it, (c) does not render fabricated results in the map, chart, or narrative panes, and (d) shows a clear message explaining what went wrong.
- Every narrative summary contains only numbers that appear in the underlying result table. No hallucinated figures.
- End-to-end latency from question submission to rendered result is under 10 seconds on a 16GB Apple Silicon Mac.
- The full system runs in a fresh clone of the repo after a single setup command, with no external network calls required at runtime (model already pulled, data already ingested, tiles already downloaded).
- The generated SQL is viewable for every query, allowing a technical audience member to verify the logic.
- The map, chart, and narrative panes all render without visual errors for each demo-script question.

---

## 13. Open Questions and Risks

Things not yet resolved that could affect scope:

- **Historical assessment data coverage.** v1 assumes at least 5 years of AV/RMV for CEID parcels will be obtainable from the existing MultcoPropTax workflow. If that turns out to be slower than expected, v1 may ship with current-year assessments only and a "historical trend" visualization that's only 2–3 years deep.
- **LLM reliability on free-text questions.** Qwen 2.5 Coder 7B is good at NL→SQL on clean schemas, but will fail on vague or unusual questions ("how's the CEID doing?"). This is a demo of what a local open-source model can do — some failures on free-text input are expected and are themselves useful demo content. The suggested-question chips guarantee a reliable path; the free-text input shows the model's real range. Failure modes should be graceful (see §8.2 error state).
- **Permit geocoding quality.** Some permit records have null geometry and rely on address geocoding. A local geocoder (e.g., Nominatim on OpenStreetMap data) should be used; v1 will document geocoding gaps.
- **Demo machine specs.** Target hardware is a MacBook Pro M3 with 16GB unified memory. Qwen 2.5 Coder 7B via Ollama fits comfortably in this envelope alongside the Next.js dev server, FastAPI, and DuckDB. The full demo stack (frontend, backend, model, tile server, database) must run on this single machine with no cloud dependencies. Demonstrating that a useful economic-intelligence tool can run entirely on a policymaker's laptop with an open-source model is a first-class goal of this PoC, not an incidental constraint.
