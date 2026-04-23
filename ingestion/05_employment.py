"""
Ingestion script 05: Download LODES8 WAC employment data for Oregon,
filter to CEID census blocks, load into DuckDB employment table.

Block geometries source: Census TIGERweb API (avoids 287MB shapefile download).
LODES WAC files: lehd.ces.census.gov/data/lodes/LODES8/or/wac/
Years available: 2002–2023

NAICS CNS01-CNS20 → sector label mapping per LODES8 tech doc.
Schema target: PRD §5.4 (employment table)
"""

import csv
import gzip
import io
import json
import sys
from pathlib import Path

import duckdb
import httpx
from shapely.geometry import shape
from shapely.ops import unary_union

ROOT = Path(__file__).parent.parent
DB_PATH = ROOT / "data" / "ceid.duckdb"
CEID_GEOJSON = ROOT / "data" / "geometries" / "ceid.geojson"
RAW_DIR = ROOT / "data" / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)

BLOCKS_CACHE = RAW_DIR / "ceid_blocks.json"
WAC_DIR = RAW_DIR / "lodes_wac"
WAC_DIR.mkdir(parents=True, exist_ok=True)

TIGERWEB_URL = (
    "https://tigerweb.geo.census.gov/arcgis/rest/services/"
    "TIGERweb/tigerWMS_Census2020/MapServer/10/query"
)
LODES_URL_TEMPLATE = (
    "https://lehd.ces.census.gov/data/lodes/LODES8/or/wac/"
    "or_wac_S000_JT00_{year}.csv.gz"
)

# CEID bounding box (slightly expanded)
CEID_BBOX = "-122.670,45.499,-122.652,45.531"

FIRST_YEAR = 2002
LAST_YEAR = 2023

# CNS01-CNS20 → NAICS supersector labels (LODES8 tech doc table)
CNS_TO_SECTOR = {
    "CNS01": "Agriculture",
    "CNS02": "Mining",
    "CNS03": "Utilities",
    "CNS04": "Construction",
    "CNS05": "Manufacturing",
    "CNS06": "Wholesale Trade",
    "CNS07": "Retail Trade",
    "CNS08": "Transportation & Warehousing",
    "CNS09": "Information",
    "CNS10": "Finance & Insurance",
    "CNS11": "Real Estate",
    "CNS12": "Professional & Technical Services",
    "CNS13": "Management",
    "CNS14": "Administrative & Support",
    "CNS15": "Educational Services",
    "CNS16": "Health Care & Social Assistance",
    "CNS17": "Arts & Entertainment",
    "CNS18": "Accommodation & Food Services",
    "CNS19": "Other Services",
    "CNS20": "Public Administration",
}


# ── block geometry download ────────────────────────────────────────────────────

def fetch_ceid_blocks(force: bool = False) -> dict[str, object]:
    """
    Download 2020 Census block geometries intersecting the CEID bbox,
    spatial-filter to CEID polygon, return {geoid: shapely_shape}.
    """
    if BLOCKS_CACHE.exists() and not force:
        print(f"  Loading cached block geometries from {BLOCKS_CACHE}")
        raw = json.loads(BLOCKS_CACHE.read_text())
        return {g: shape(geom) for g, geom in raw.items()}

    ceid_poly = shape(json.loads(CEID_GEOJSON.read_text())["features"][0]["geometry"])

    all_features = []
    offset = 0
    page_size = 200
    print("  Downloading 2020 Census block geometries (TIGERweb)...")

    with httpx.Client(timeout=60) as client:
        while True:
            params = {
                "geometry": CEID_BBOX,
                "geometryType": "esriGeometryEnvelope",
                "inSR": "4326",
                "spatialRel": "esriSpatialRelIntersects",
                "outFields": "GEOID,STATE,COUNTY,TRACT,BLOCK",
                "outSR": "4326",
                "returnGeometry": "true",
                "f": "json",
                "resultOffset": offset,
                "resultRecordCount": page_size,
            }
            r = client.get(TIGERWEB_URL, params=params)
            r.raise_for_status()
            data = r.json()
            batch = data.get("features", [])
            all_features.extend(batch)
            if not data.get("exceededTransferLimit") or len(batch) < page_size:
                break
            offset += len(batch)

    print(f"  Downloaded {len(all_features)} blocks in bbox")

    # Spatial filter to CEID polygon
    ceid_blocks: dict[str, dict] = {}
    for f in all_features:
        geoid = f["attributes"].get("GEOID", "")
        rings = f.get("geometry", {}).get("rings", [])
        if not rings:
            continue
        try:
            from shapely.geometry import Polygon
            polys = [Polygon(r) for r in rings if len(r) >= 4]
            block_shape = unary_union(polys) if polys else None
        except Exception:
            continue
        if block_shape and not block_shape.is_empty:
            if ceid_poly.intersects(block_shape):
                ceid_blocks[geoid] = block_shape

    print(f"  {len(ceid_blocks)} blocks intersect CEID polygon")

    # Cache as GeoJSON-like dicts
    BLOCKS_CACHE.write_text(json.dumps(
        {g: s.__geo_interface__ for g, s in ceid_blocks.items()}
    ))
    return ceid_blocks


# ── LODES WAC download ─────────────────────────────────────────────────────────

def download_wac_year(year: int, force: bool = False) -> list[dict] | None:
    cache_path = WAC_DIR / f"or_wac_{year}.json"
    if cache_path.exists() and not force:
        return json.loads(cache_path.read_text())

    url = LODES_URL_TEMPLATE.format(year=year)
    try:
        with httpx.Client(timeout=60) as client:
            r = client.get(url)
            if r.status_code == 404:
                return None
            r.raise_for_status()
    except httpx.HTTPError as e:
        print(f"    {year}: HTTP error {e} — skipping")
        return None

    rows = []
    with gzip.open(io.BytesIO(r.content), "rt", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append(row)

    cache_path.write_text(json.dumps(rows))
    return rows


# ── aggregate WAC to sectors ───────────────────────────────────────────────────

def aggregate_year(
    rows: list[dict],
    ceid_geoids: set[str],
    year: int,
) -> list[dict]:
    """
    For each CEID block × sector, sum jobs and emit one employment row.
    Also emit a total-jobs row (sector = "Total").
    """
    # block_geoid → {sector → jobs}
    block_sector: dict[str, dict[str, int]] = {}

    for row in rows:
        geoid = row.get("w_geocode", "")
        if geoid not in ceid_geoids:
            continue

        if geoid not in block_sector:
            block_sector[geoid] = {}

        total = int(row.get("C000", 0) or 0)
        block_sector[geoid]["Total"] = block_sector[geoid].get("Total", 0) + total

        for cns, label in CNS_TO_SECTOR.items():
            val = int(row.get(cns, 0) or 0)
            if val > 0:
                block_sector[geoid][label] = block_sector[geoid].get(label, 0) + val

    result = []
    for geoid, sectors in block_sector.items():
        for sector, jobs in sectors.items():
            result.append({
                "block_geoid": geoid,
                "year": year,
                "industry_sector": sector,
                "total_jobs": jobs,
                "in_ceid": True,
            })
    return result


# ── DuckDB load ────────────────────────────────────────────────────────────────

def create_employment_table(con: duckdb.DuckDBPyConnection) -> None:
    con.execute("DROP TABLE IF EXISTS employment")
    con.execute("""
        CREATE TABLE employment (
            block_geoid     VARCHAR,
            year            INTEGER,
            industry_sector VARCHAR,
            total_jobs      INTEGER,
            in_ceid         BOOLEAN,
            PRIMARY KEY (block_geoid, year, industry_sector)
        )
    """)


def insert_rows(con: duckdb.DuckDBPyConnection, rows: list[dict]) -> None:
    if not rows:
        return
    con.executemany(
        "INSERT INTO employment VALUES (?, ?, ?, ?, ?)",
        [(r["block_geoid"], r["year"], r["industry_sector"],
          r["total_jobs"], r["in_ceid"]) for r in rows],
    )


# ── main ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    force = "--force" in sys.argv
    print("==> 05_employment.py")

    if not CEID_GEOJSON.exists():
        print("ERROR: ceid.geojson not found — run 01_geometries.py first")
        sys.exit(1)

    # 1. Get CEID block geometries
    ceid_blocks = fetch_ceid_blocks(force=force)
    ceid_geoids = set(ceid_blocks.keys())
    print(f"  CEID block count: {len(ceid_geoids)}")

    # 2. Download WAC files and aggregate
    con = duckdb.connect(str(DB_PATH))
    con.execute("LOAD spatial;")
    create_employment_table(con)

    years_loaded = []
    years_missing = []
    total_rows = 0

    for year in range(FIRST_YEAR, LAST_YEAR + 1):
        cache_path = WAC_DIR / f"or_wac_{year}.json"
        if not cache_path.exists() or force:
            print(f"  Downloading LODES WAC {year}...", end=" ", flush=True)
        wac_rows = download_wac_year(year, force=force)
        if wac_rows is None:
            print(f"  {year}: not available — skipping")
            years_missing.append(year)
            continue

        emp_rows = aggregate_year(wac_rows, ceid_geoids, year)
        insert_rows(con, emp_rows)
        years_loaded.append(year)
        total_rows += len(emp_rows)
        if not cache_path.exists() or force:
            print(f"done ({len(emp_rows)} rows)")

    print(f"\n  Years loaded: {len(years_loaded)} ({years_loaded[0]}–{years_loaded[-1]})")
    if years_missing:
        print(f"  Years missing: {years_missing}")
    print(f"  Total employment rows: {total_rows}")

    # 3. Summary stats
    latest = max(years_loaded)
    total_jobs = con.execute(
        f"SELECT SUM(total_jobs) FROM employment WHERE year={latest} AND industry_sector='Total'"
    ).fetchone()[0]

    sector_breakdown = con.execute(f"""
        SELECT industry_sector, SUM(total_jobs) jobs
        FROM employment
        WHERE year={latest} AND industry_sector != 'Total'
        GROUP BY industry_sector
        ORDER BY jobs DESC
        LIMIT 8
    """).fetchall()

    # Rough trend: total jobs earliest vs latest
    earliest = min(years_loaded)
    jobs_early = con.execute(
        f"SELECT SUM(total_jobs) FROM employment WHERE year={earliest} AND industry_sector='Total'"
    ).fetchone()[0]

    print(f"\n  Total jobs in CEID ({latest}): {total_jobs:,}")
    print(f"  Total jobs in CEID ({earliest}): {jobs_early:,}")
    trend = "up" if total_jobs > jobs_early else "down" if total_jobs < jobs_early else "flat"
    print(f"  Trend {earliest}→{latest}: {trend} ({jobs_early:,} → {total_jobs:,})")
    print(f"  Top sectors in {latest}:")
    for sector, jobs in sector_breakdown:
        print(f"    {sector}: {jobs:,}")

    con.close()
    print("  Done.")
