import json
import os
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel

from app.db import get_connection, get_schema
from app.llm import generate_sql, generate_narrative
from app.queries import QUERIES
from app.validator import validate

ROOT = Path(__file__).parent.parent.parent
GEOMETRIES_DIR = ROOT / "data" / "geometries"
TILES_DIR = ROOT / "data" / "tiles"

DATA_SOURCES = [
    {
        "name": "Building Permit Details",
        "description": "Building permits issued by Portland Bureau of Development Services, filtered to the Central Eastside Industrial District.",
        "url": "https://portlandmaps.com/od/rest/services/COP_OpenData_PlanningDevelopment/MapServer/1288",
        "table": "permits",
        "coverage": "2000-01-01 to 2021-11-08",
        "notes": "Layer last updated 2021-11-08. 907 unique permits after deduplication.",
    },
    {
        "name": "Multnomah County Taxlot Parcels",
        "description": "Current parcel boundaries and assessed values for all tax lots in the CEID.",
        "url": "https://services5.arcgis.com/rlv3xZRXjnXpkTlB/arcgis/rest/services/Multnomah_County_Taxlot_Parcels/FeatureServer/0",
        "table": "parcels, assessments",
        "coverage": "Assessment year 2025",
        "notes": "1351 parcels. AV/RMV from roll values (ROLLM50, ROLLLAND, ROLLIMP).",
    },
    {
        "name": "LEHD LODES8 Oregon WAC",
        "description": "Longitudinal Employer-Household Dynamics Workplace Area Characteristics data for Oregon census blocks intersecting the CEID.",
        "url": "https://lehd.ces.census.gov/data/lodes/LODES8/or/wac/",
        "table": "employment",
        "coverage": "2002 to 2023",
        "notes": "22 years loaded. 345 CEID census blocks. 2-year lag from current year.",
    },
    {
        "name": "Portland Business Districts (CEID boundary)",
        "description": "CEID polygon boundary from the Portland Business Districts layer.",
        "url": "https://portlandmaps.com/od/rest/services/COP_OpenData_Boundary/MapServer/11",
        "table": "— (geometry reference file)",
        "coverage": "Static reference",
        "notes": "Feature name: 'Central Eastside Industrial Council'.",
    },
    {
        "name": "Portland Neighborhood Boundaries",
        "description": "Neighborhood boundary polygons used to assign neighborhood to each parcel.",
        "url": "https://portlandmaps.com/od/rest/services/COP_OpenData_Boundary/MapServer/3",
        "table": "— (geometry reference file)",
        "coverage": "Static reference",
        "notes": "125 neighborhood features. CEID spans Buckman, Hosford-Abernethy, Kerns.",
    },
    {
        "name": "Protomaps Base Tiles",
        "description": "Vector tile base map for the map pane.",
        "url": "https://protomaps.com/",
        "table": "— (tile file)",
        "coverage": "Portland metro area",
        "notes": "Served locally from data/tiles/portland.pmtiles. No external tile calls at runtime.",
    },
]

app = FastAPI(title="CEID Economic Intelligence API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:3001"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/schema")
def schema():
    return get_schema()


class QueryRequest(BaseModel):
    template: str | None = None
    question: str | None = None


QUERY_TIMEOUT = 10  # seconds


def _infer_result_shape(columns: list[str], rows: list[list[Any]]) -> dict:
    """Infer result_shape and chart_meta from column names and row data."""
    has_geom = "geometry" in columns
    col_set = set(columns)

    # Spatial polygons: geometry + parcels-style columns
    if has_geom and ("parcel_id" in col_set or "av_rmv_gap" in col_set):
        y_col = next((c for c in ["av_rmv_gap", "real_market_value", "assessed_value"] if c in col_set), columns[0])
        return {
            "result_shape": "spatial_polygons",
            "meta": {"x_axis": "", "y_axis": y_col, "series": None},
        }

    # Spatial points: geometry + permit-style columns
    if has_geom:
        return {
            "result_shape": "spatial_points",
            "meta": {"x_axis": "", "y_axis": "", "series": None},
        }

    # Time series: year column + numeric columns
    if "year" in col_set:
        numeric_cols = [c for c in columns if c not in ("year",) and rows and isinstance(rows[0][columns.index(c)], (int, float))]
        y_col = numeric_cols[0] if numeric_cols else columns[-1]
        # Check for a series column (categorical)
        series_col = next((c for c in columns if c not in ("year", y_col) and rows and isinstance(rows[0][columns.index(c)], str)), None)
        return {
            "result_shape": "time_series",
            "meta": {"x_axis": "year", "y_axis": y_col, "series": series_col},
        }

    # Table fallback
    return {
        "result_shape": "table",
        "meta": {"x_axis": columns[0] if columns else "", "y_axis": columns[-1] if len(columns) > 1 else "", "series": None},
    }


def _execute_sql(sql: str) -> tuple[list[str], list[list[Any]]]:
    """Run SQL and return (columns, rows). Raises on error."""
    con = get_connection()
    try:
        result = con.execute(sql).fetchall()
        columns = [desc[0] for desc in con.description]
    finally:
        con.close()

    safe_rows: list[list[Any]] = []
    for row in result:
        safe_row = []
        for val in row:
            if val is None:
                safe_row.append(None)
            elif isinstance(val, (int, float, str, bool)):
                safe_row.append(val)
            else:
                safe_row.append(str(val))
        safe_rows.append(safe_row)

    return columns, safe_rows


@app.post("/query")
def query(req: QueryRequest):
    # ── Template path ──────────────────────────────────────────────────────────
    if req.template:
        if req.template not in QUERIES:
            raise HTTPException(status_code=400, detail=f"Unknown template: {req.template}")

        q = QUERIES[req.template]
        sql = q["sql"]
        try:
            columns, safe_rows = _execute_sql(sql)
        except Exception as e:
            return {
                "sql": sql, "columns": [], "rows": [],
                "result_shape": "error", "narrative": "",
                "error": str(e), "meta": {},
            }

        narrative = generate_narrative(columns, safe_rows)
        return {
            "sql": sql,
            "columns": columns,
            "rows": safe_rows,
            "result_shape": q["result_shape"],
            "narrative": narrative,
            "error": None,
            "meta": q["chart_meta"],
        }

    # ── Free-text / LLM path ───────────────────────────────────────────────────
    question = (req.question or "").strip()
    if not question:
        return {
            "sql": "", "columns": [], "rows": [],
            "result_shape": "error", "narrative": "",
            "error": "Please enter a question.", "meta": {},
        }

    # 1. Generate SQL
    try:
        raw_sql = generate_sql(question)
    except Exception as e:
        return {
            "sql": "", "columns": [], "rows": [],
            "result_shape": "error", "narrative": "",
            "error": f"LLM error: {e}", "meta": {},
        }

    # 2. Validate
    cleaned_sql, err = validate(raw_sql)
    if err:
        return {
            "sql": raw_sql, "columns": [], "rows": [],
            "result_shape": "error", "narrative": "",
            "error": f"Validation error: {err}", "meta": {},
        }

    # 3. Execute with timeout
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(_execute_sql, cleaned_sql)
            columns, safe_rows = future.result(timeout=QUERY_TIMEOUT)
    except FuturesTimeout:
        return {
            "sql": cleaned_sql, "columns": [], "rows": [],
            "result_shape": "error", "narrative": "",
            "error": "Query timed out (10s limit).", "meta": {},
        }
    except Exception as e:
        return {
            "sql": cleaned_sql, "columns": [], "rows": [],
            "result_shape": "error", "narrative": "",
            "error": f"Query execution error: {e}", "meta": {},
        }

    # 4. Infer shape + generate narrative
    shape_meta = _infer_result_shape(columns, safe_rows)
    narrative = generate_narrative(columns, safe_rows)

    return {
        "sql": cleaned_sql,
        "columns": columns,
        "rows": safe_rows,
        "result_shape": shape_meta["result_shape"],
        "narrative": narrative,
        "error": None,
        "meta": shape_meta["meta"],
    }


@app.get("/geometries/ceid")
def geometries_ceid():
    path = GEOMETRIES_DIR / "ceid.geojson"
    if not path.exists():
        raise HTTPException(status_code=404, detail="ceid.geojson not found — run make ingest first")
    return Response(content=path.read_text(), media_type="application/geo+json")


@app.get("/geometries/neighborhoods")
def geometries_neighborhoods():
    path = GEOMETRIES_DIR / "neighborhoods.geojson"
    if not path.exists():
        raise HTTPException(status_code=404, detail="neighborhoods.geojson not found — run make ingest first")
    return Response(content=path.read_text(), media_type="application/geo+json")


_LAND_USE_CATEGORY = {
    "Factory/Industrial": "industrial",
    "Storage": "industrial",
    "Assembly": "industrial",
    "Business": "commercial",
    "Mercantile": "commercial",
    "Apartments/Condos (3 or more units)": "residential",
    "Single Family Dwelling": "residential",
    "Duplex": "residential",
    "Townhouse (3 or more units)": "residential",
    "Townhouse (2 Units)": "residential",
    "Special Residential": "residential",
    "Hotel/Motel": "residential",
}


@app.get("/geometries/parcels")
def geometries_parcels():
    """All parcel polygons with land-use category derived from most recent permit sub_type."""
    con = get_connection()
    try:
        rows = con.execute("""
            SELECT
                pa.parcel_id,
                pa.address,
                pa.neighborhood,
                ST_AsGeoJSON(pa.geometry) AS geometry,
                pe.sub_type
            FROM parcels pa
            LEFT JOIN (
                SELECT parcel_id, sub_type
                FROM permits
                WHERE issue_date IS NOT NULL
                QUALIFY ROW_NUMBER() OVER (PARTITION BY parcel_id ORDER BY issue_date DESC) = 1
            ) pe ON pa.parcel_id = pe.parcel_id
            WHERE pa.geometry IS NOT NULL
        """).fetchall()
    finally:
        con.close()

    features = []
    for parcel_id, address, neighborhood, geom_str, sub_type in rows:
        category = _LAND_USE_CATEGORY.get(sub_type, "unknown") if sub_type else "unknown"
        features.append({
            "type": "Feature",
            "geometry": json.loads(geom_str),
            "properties": {
                "parcel_id": parcel_id,
                "address": address,
                "neighborhood": neighborhood,
                "sub_type": sub_type,
                "land_use": category,
            },
        })

    fc = json.dumps({"type": "FeatureCollection", "features": features})
    return Response(content=fc, media_type="application/geo+json")


@app.get("/data-sources")
def data_sources():
    sources = []
    for s in DATA_SOURCES:
        entry = dict(s)
        # Add file modification time for tile/geometry files
        if s["table"].startswith("—"):
            if "tiles" in s["notes"]:
                p = TILES_DIR / "portland.pmtiles"
            elif "CEID" in s["name"]:
                p = GEOMETRIES_DIR / "ceid.geojson"
            else:
                p = GEOMETRIES_DIR / "neighborhoods.geojson"
            if p.exists():
                ts = datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc)
                entry["ingested_at"] = ts.strftime("%Y-%m-%d")
            else:
                entry["ingested_at"] = None
        else:
            db_path = ROOT / "data" / "ceid.duckdb"
            if db_path.exists():
                ts = datetime.fromtimestamp(db_path.stat().st_mtime, tz=timezone.utc)
                entry["ingested_at"] = ts.strftime("%Y-%m-%d")
            else:
                entry["ingested_at"] = None
        sources.append(entry)
    return sources


@app.get("/tiles/{filename}")
def serve_tiles(filename: str, request: Request):
    """Serve .pmtiles file with HTTP range request support for the MapLibre PMTiles protocol."""
    if not filename.endswith(".pmtiles"):
        raise HTTPException(status_code=400, detail="Only .pmtiles files are served here.")
    path = TILES_DIR / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"{filename} not found — run make tiles first")

    file_size = path.stat().st_size
    range_header = request.headers.get("range")

    base_headers = {
        "Access-Control-Allow-Origin": "*",
        "Cache-Control": "public, max-age=86400",
        "Accept-Ranges": "bytes",
        "Content-Length": str(file_size),
    }

    if range_header:
        # Parse "bytes=start-end"
        try:
            byte_range = range_header.replace("bytes=", "")
            start_str, end_str = byte_range.split("-")
            start = int(start_str)
            end = int(end_str) if end_str else file_size - 1
        except (ValueError, AttributeError):
            raise HTTPException(status_code=416, detail="Invalid Range header")

        end = min(end, file_size - 1)
        length = end - start + 1

        with open(path, "rb") as f:
            f.seek(start)
            data = f.read(length)

        return Response(
            content=data,
            status_code=206,
            media_type="application/octet-stream",
            headers={
                **base_headers,
                "Content-Length": str(length),
                "Content-Range": f"bytes {start}-{end}/{file_size}",
            },
        )

    return Response(
        content=path.read_bytes(),
        media_type="application/octet-stream",
        headers=base_headers,
    )
