"""
LLM client for Ollama. Provides:
  generate_sql(question, schema) -> str
  generate_narrative(result) -> str
"""

import re
from typing import Any

import ollama

MODEL = "qwen2.5-coder:7b"
OLLAMA_HOST = "http://localhost:11434"

# ── Schema description injected into every SQL prompt ─────────────────────────

SCHEMA_DESCRIPTION = """
Database: DuckDB  |  All tables are read-only. Data covers Portland's Central Eastside Industrial District (CEID).

TABLE: permits
  permit_number    VARCHAR  -- primary key
  parcel_id        VARCHAR  -- FK to parcels, may be null
  issue_date       DATE     -- use this for time-series queries (canonical date)
  application_date DATE
  final_date       DATE
  work_type        VARCHAR  -- values: 'Addition', 'Alteration', 'New Construction'
  sub_type         VARCHAR  -- values: 'Business', 'Factory/Industrial', 'Assembly', 'Storage',
                            --         'Apartments/Condos (3 or more units)', 'Mercantile',
                            --         'Single Family Dwelling', 'Townhouse (3 or more units)',
                            --         'Duplex', 'Educational', 'Institutional', 'Townhouse (2 Units)'
  work_description VARCHAR
  valuation        DOUBLE   -- applicant-declared construction value in dollars
  status           VARCHAR
  address          VARCHAR
  geometry         GEOMETRY -- point (use ST_AsGeoJSON(geometry) to serialize)
  Date range: 2000-01-01 to 2021-11-08

TABLE: parcels
  parcel_id      VARCHAR  -- primary key (Multnomah County R-number, e.g. 'R149946')
  address        VARCHAR
  neighborhood   VARCHAR  -- values: 'BUCKMAN', 'HOSFORD-ABERNETHY', 'KERNS'
  in_ceid        BOOLEAN  -- always true in this database
  geometry       GEOMETRY -- polygon (use ST_AsGeoJSON(geometry) to serialize)
  land_area_sqft DOUBLE

TABLE: assessments
  parcel_id         VARCHAR  -- FK to parcels
  year              INTEGER  -- assessment year; current data: 2025
  assessed_value    DOUBLE   -- Measure 50 capped AV (often much lower than RMV)
  real_market_value DOUBLE   -- total RMV = land_value + improvement_value
  land_value        DOUBLE
  improvement_value DOUBLE
  tax_amount        DOUBLE   -- may be null

TABLE: employment
  block_geoid     VARCHAR  -- 2020 Census block GEOID
  year            INTEGER  -- 2002 to 2023
  industry_sector VARCHAR  -- NAICS supersector name or 'Total'
                           -- sectors: 'Manufacturing', 'Wholesale Trade',
                           --   'Transportation & Warehousing', 'Construction',
                           --   'Professional & Technical Services', 'Retail Trade',
                           --   'Accommodation & Food Services', 'Health Care & Social Assistance',
                           --   'Information', 'Finance & Insurance', 'Real Estate',
                           --   'Administrative & Support', 'Educational Services',
                           --   'Arts & Entertainment', 'Public Administration',
                           --   'Other Services', 'Management', 'Utilities',
                           --   'Agriculture', 'Mining', 'Total'
  total_jobs      INTEGER
  in_ceid         BOOLEAN  -- always true in this database

NOTES:
- Always filter employment with in_ceid = true (redundant but explicit)
- Use EXTRACT(YEAR FROM issue_date) to get year from date columns
- Use ST_AsGeoJSON(geometry) to include geometry in results
- Always add LIMIT 10000 if the query might return many rows
- Do NOT query tables or columns not listed above
- Do NOT use DDL, DML, or multi-statement queries
- permits does NOT have an in_ceid column — join permits to parcels ON parcel_id if you need CEID filtering via parcels.in_ceid
- assessments does NOT have an in_ceid column — join assessments to parcels ON parcel_id if needed
""".strip()

# ── Few-shot examples ──────────────────────────────────────────────────────────

FEW_SHOT_EXAMPLES = [
    {
        "question": "How many permits were issued each year?",
        "sql": """SELECT CAST(EXTRACT(YEAR FROM issue_date) AS INTEGER) AS year,
       COUNT(*) AS permit_count
FROM permits
WHERE issue_date IS NOT NULL
GROUP BY year
ORDER BY year""",
    },
    {
        "question": "How has building permit activity changed over the last 10 years, broken down by work type?",
        "sql": """SELECT CAST(EXTRACT(YEAR FROM issue_date) AS INTEGER) AS year,
       work_type,
       COUNT(*) AS permit_count
FROM permits
WHERE issue_date >= '2012-01-01'
  AND work_type IS NOT NULL
GROUP BY year, work_type
ORDER BY year, work_type""",
    },
    {
        "question": "Which parcels have the largest divergence between assessed value and real market value?",
        "sql": """SELECT a.parcel_id,
       p.address,
       a.assessed_value,
       a.real_market_value,
       CAST(a.real_market_value - a.assessed_value AS INTEGER) AS av_rmv_gap,
       ROUND(a.real_market_value / NULLIF(a.assessed_value, 0), 2) AS rmv_to_av_ratio,
       ST_AsGeoJSON(p.geometry) AS geometry
FROM assessments a
JOIN parcels p ON a.parcel_id = p.parcel_id
WHERE a.real_market_value > 0
  AND a.assessed_value > 0
ORDER BY av_rmv_gap DESC
LIMIT 50""",
    },
    {
        "question": "How has manufacturing employment changed since 2002?",
        "sql": """SELECT year,
       SUM(total_jobs) AS total_jobs
FROM employment
WHERE industry_sector = 'Manufacturing'
  AND in_ceid = true
GROUP BY year
ORDER BY year""",
    },
    {
        "question": "How has industrial employment in the CEID changed since 2002?",
        "sql": """SELECT year,
       industry_sector,
       SUM(total_jobs) AS total_jobs
FROM employment
WHERE industry_sector IN ('Manufacturing', 'Wholesale Trade',
      'Transportation & Warehousing', 'Construction')
  AND in_ceid = true
GROUP BY year, industry_sector
ORDER BY year, industry_sector""",
    },
    {
        "question": "What kinds of new construction have been permitted in the last 3 years?",
        "sql": """SELECT permit_number,
       sub_type,
       work_description,
       CAST(issue_date AS VARCHAR) AS issue_date,
       CAST(valuation AS INTEGER) AS valuation,
       ST_AsGeoJSON(geometry) AS geometry
FROM permits
WHERE work_type = 'New Construction'
  AND issue_date >= '2019-01-01'
  AND geometry IS NOT NULL
ORDER BY issue_date DESC""",
    },
    {
        "question": "Has the mix of commercial vs industrial permits shifted since 2018?",
        "sql": """SELECT CAST(EXTRACT(YEAR FROM issue_date) AS INTEGER) AS year,
       CASE
         WHEN sub_type IN ('Business', 'Mercantile') THEN 'Commercial'
         WHEN sub_type = 'Factory/Industrial'        THEN 'Industrial'
       END AS permit_category,
       COUNT(*) AS permit_count
FROM permits
WHERE issue_date >= '2018-01-01'
  AND sub_type IN ('Business', 'Mercantile', 'Factory/Industrial')
GROUP BY year, permit_category
ORDER BY year, permit_category""",
    },
    {
        "question": "What is the total assessed value of all CEID parcels?",
        "sql": """SELECT CAST(SUM(assessed_value) AS BIGINT) AS total_assessed_value,
       CAST(SUM(real_market_value) AS BIGINT) AS total_real_market_value,
       COUNT(*) AS parcel_count
FROM assessments
WHERE year = 2025""",
    },
    {
        "question": "Show all new apartment permits in the CEID since 2015",
        "sql": """SELECT permit_number,
       sub_type,
       work_description,
       CAST(issue_date AS VARCHAR) AS issue_date,
       CAST(valuation AS INTEGER) AS valuation,
       address,
       ST_AsGeoJSON(geometry) AS geometry
FROM permits
WHERE sub_type = 'Apartments/Condos (3 or more units)'
  AND issue_date >= '2015-01-01'
ORDER BY issue_date DESC""",
    },
    {
        "question": "How many businesses are in the CEID?",
        "sql": """SELECT COUNT(DISTINCT pe.permit_number) AS business_permit_count
FROM permits pe
JOIN parcels pa ON pe.parcel_id = pa.parcel_id
WHERE pe.sub_type = 'Business'
  AND pa.in_ceid = true""",
    },
    {
        "question": "What is the breakdown of employment by sector in 2023?",
        "sql": """SELECT industry_sector,
       SUM(total_jobs) AS total_jobs
FROM employment
WHERE year = 2023
  AND industry_sector != 'Total'
  AND in_ceid = true
GROUP BY industry_sector
ORDER BY total_jobs DESC""",
    },
]

# ── System prompt builder ──────────────────────────────────────────────────────

def _build_sql_system_prompt() -> str:
    examples_text = "\n\n".join(
        f"Q: {ex['question']}\nSQL:\n{ex['sql']}"
        for ex in FEW_SHOT_EXAMPLES
    )
    return f"""You are a SQL expert. Convert the user's natural-language question into a single DuckDB SQL SELECT query against the schema below.

RULES (follow exactly):
1. Output ONLY the SQL query — no markdown fences, no explanation, no commentary.
2. The query must be a single SELECT statement. No DDL, no DML, no PRAGMA, no ATTACH.
3. Only reference tables and columns defined in the schema below.
4. Always include LIMIT 10000 if the result might be large.
5. For date arithmetic use DATE literals: DATE '2020-01-01'.
6. To include geometry use: ST_AsGeoJSON(geometry) AS geometry
7. For year extraction: CAST(EXTRACT(YEAR FROM date_col) AS INTEGER)
8. Never produce markdown code fences or backticks around the SQL.

SCHEMA:
{SCHEMA_DESCRIPTION}

EXAMPLES:
{examples_text}"""


def _build_narrative_system_prompt() -> str:
    return """You are writing a brief factual summary of a query result table.

STRICT RULES — follow every one exactly:
1. Output 2 to 4 plain prose sentences only. No bullet points, no numbered lists, no markdown, no headers.
2. Every number you write MUST appear verbatim in the data rows shown below. Do NOT add, subtract, multiply, or derive any number from the data.
3. Do NOT describe the table structure, column names, or what the columns mean.
4. Do NOT speculate about causes, trends beyond the data, or policy implications.
5. Pick 2-3 specific rows or values from the data and describe them directly in sentences.
6. If the data has many rows, mention the range or a few representative values only — do not invent aggregate totals.
7. Keep it factual, neutral, and under 100 words."""


# ── Public API ─────────────────────────────────────────────────────────────────

def generate_sql(question: str) -> str:
    """Call Ollama to generate SQL for the given question. Returns raw SQL string."""
    client = ollama.Client(host=OLLAMA_HOST)
    response = client.chat(
        model=MODEL,
        messages=[
            {"role": "system", "content": _build_sql_system_prompt()},
            {"role": "user", "content": question},
        ],
        options={"temperature": 0, "num_predict": 512},
    )
    raw = response.message.content.strip()
    # Strip markdown fences if the model wrapped despite instructions
    raw = re.sub(r"^```(?:sql)?\s*", "", raw, flags=re.IGNORECASE)
    raw = re.sub(r"\s*```$", "", raw)
    return raw.strip()


def generate_narrative(columns: list[str], rows: list[list[Any]]) -> str:
    """Call Ollama to generate a plain-prose summary of query results."""
    client = ollama.Client(host=OLLAMA_HOST)

    # Show up to 10 rows as labelled records (easier for the model than large markdown tables)
    max_rows = min(len(rows), 10)
    # Skip geometry column for the narrative
    skip_cols = {i for i, c in enumerate(columns) if c == "geometry"}
    display_cols = [c for i, c in enumerate(columns) if i not in skip_cols]

    record_lines = []
    for row in rows[:max_rows]:
        vals = [str(row[i]) if row[i] is not None else "—"
                for i in range(len(columns)) if i not in skip_cols]
        record_lines.append("  " + ", ".join(f"{c}: {v}" for c, v in zip(display_cols, vals)))

    data_text = "\n".join(record_lines)
    if len(rows) > max_rows:
        data_text += f"\n  ... ({len(rows) - max_rows} more rows not shown)"

    user_msg = (
        f"Write 2-4 plain prose sentences about this data. "
        f"Only reference numbers that appear verbatim in the rows below. "
        f"Do not compute totals. Do not use lists.\n\n"
        f"Rows ({len(rows)} total, first {max_rows} shown):\n{data_text}"
    )

    response = client.chat(
        model=MODEL,
        messages=[
            {"role": "system", "content": _build_narrative_system_prompt()},
            {"role": "user", "content": user_msg},
        ],
        options={"temperature": 0, "num_predict": 512},
    )
    return response.message.content.strip()
