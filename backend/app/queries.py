"""
Hardcoded SQL queries for the five demo-script questions (PRD §10).
Each entry: sql, result_shape, chart_meta (hints for the frontend renderer).
"""

from typing import TypedDict


class QueryMeta(TypedDict):
    x_axis: str
    y_axis: str
    series: str | None


class QueryDef(TypedDict):
    sql: str
    result_shape: str
    chart_meta: QueryMeta
    narrative_placeholder: str


QUERIES: dict[str, QueryDef] = {
    # Q1 ── Permit trends by work type, last 10 years of data
    "permit_trends": {
        "sql": """
SELECT
    CAST(EXTRACT(YEAR FROM issue_date) AS INTEGER) AS year,
    work_type,
    COUNT(*) AS permit_count
FROM permits
WHERE issue_date >= '2012-01-01'
  AND work_type IS NOT NULL
GROUP BY year, work_type
ORDER BY year, work_type
""".strip(),
        "result_shape": "time_series",
        "chart_meta": {"x_axis": "year", "y_axis": "permit_count", "series": "work_type"},
        "narrative_placeholder": (
            "Building permit activity in the CEID has varied over the last decade. "
            "Alteration permits dominate, while new construction peaked in recent years. "
            "Data covers permits issued 2012–2021."
        ),
    },

    # Q2 ── Top 50 parcels by AV-vs-RMV divergence
    "av_rmv_divergence": {
        "sql": """
SELECT
    a.parcel_id,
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
LIMIT 50
""".strip(),
        "result_shape": "spatial_polygons",
        "chart_meta": {"x_axis": "address", "y_axis": "av_rmv_gap", "series": None},
        "narrative_placeholder": (
            "Oregon Measure 50 caps assessed value growth at 3% per year, "
            "so parcels held since the 1990s show the largest divergence from real market value. "
            "The top parcels shown here have real market values many times their assessed value."
        ),
    },

    # Q3 ── Industrial employment by sector, 2002–2023
    "industrial_employment": {
        "sql": """
SELECT
    year,
    industry_sector,
    SUM(total_jobs) AS total_jobs
FROM employment
WHERE industry_sector IN (
    'Manufacturing',
    'Wholesale Trade',
    'Transportation & Warehousing',
    'Construction'
  )
  AND in_ceid = true
GROUP BY year, industry_sector
ORDER BY year, industry_sector
""".strip(),
        "result_shape": "time_series",
        "chart_meta": {"x_axis": "year", "y_axis": "total_jobs", "series": "industry_sector"},
        "narrative_placeholder": (
            "Industrial employment in the CEID covers manufacturing, wholesale, "
            "transportation, and construction. The data shows the trend from 2002 through 2023 "
            "including the COVID-19 dip in 2020–2021."
        ),
    },

    # Q4 ── New construction permits, last 3 years of data (2019–2021)
    "new_construction_types": {
        "sql": """
SELECT
    permit_number,
    sub_type,
    work_description,
    CAST(issue_date AS VARCHAR) AS issue_date,
    CAST(valuation AS INTEGER) AS valuation,
    ST_AsGeoJSON(geometry) AS geometry
FROM permits
WHERE work_type = 'New Construction'
  AND issue_date >= '2019-01-01'
  AND geometry IS NOT NULL
ORDER BY issue_date DESC
""".strip(),
        "result_shape": "spatial_points",
        "chart_meta": {"x_axis": "sub_type", "y_axis": "permit_number", "series": None},
        "narrative_placeholder": (
            "New construction permits in the CEID from 2019 to 2021 are shown as points on the map. "
            "Residential types (townhouses, apartments) dominate recent new construction activity."
        ),
    },

    # Q5 ── Commercial vs industrial permit mix since 2014
    "commercial_vs_industrial": {
        "sql": """
SELECT
    CAST(EXTRACT(YEAR FROM issue_date) AS INTEGER) AS year,
    CASE
        WHEN sub_type IN ('Business', 'Mercantile') THEN 'Commercial'
        WHEN sub_type = 'Factory/Industrial'        THEN 'Industrial'
    END AS permit_category,
    COUNT(*) AS permit_count
FROM permits
WHERE issue_date >= '2014-01-01'
  AND sub_type IN ('Business', 'Mercantile', 'Factory/Industrial')
GROUP BY year, permit_category
ORDER BY year, permit_category
""".strip(),
        "result_shape": "time_series",
        "chart_meta": {"x_axis": "year", "y_axis": "permit_count", "series": "permit_category"},
        "narrative_placeholder": (
            "Commercial permits (Business + Mercantile) have consistently outnumbered "
            "industrial permits (Factory/Industrial) in the CEID since 2014, "
            "suggesting a gradual shift in the district's land use mix."
        ),
    },
}
