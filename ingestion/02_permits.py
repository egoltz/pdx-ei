"""
Ingestion script 02: Download Building Permit Details for the CEID and load into DuckDB.

Source: portlandmaps.com/od/rest/services/COP_OpenData_PlanningDevelopment/MapServer/1288
Filter: property_business_association LIKE '%Central Eastside%'
        + post-filter with shapely against CEID polygon to catch any extras.

Schema target: PRD §5.3 (permits table)
"""

import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import httpx
from shapely.geometry import Point, shape

ROOT = Path(__file__).parent.parent
DB_PATH = ROOT / "data" / "ceid.duckdb"
CEID_GEOJSON = ROOT / "data" / "geometries" / "ceid.geojson"
RAW_DIR = ROOT / "data" / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)
RAW_CACHE = RAW_DIR / "permits_raw.json"

PERMITS_URL = (
    "https://www.portlandmaps.com/od/rest/services/"
    "COP_OpenData_PlanningDevelopment/MapServer/1288/query"
)
PAGE_SIZE = 200

FIELDS = [
    "folder_number",
    "property_r_number",
    "issued_date",
    "in_date",
    "final_date",
    "work_type",
    "sub_type",
    "description",
    "building_final_valuation",
    "building_submitted_valuation",
    "status",
    "property_address",
    "web_merc_x",
    "web_merc_y",
]


# ── coordinate conversion ──────────────────────────────────────────────────────

def webmerc_to_wgs84(x: float, y: float) -> tuple[float, float]:
    """Convert Web Mercator (EPSG:3857) to WGS84 lon/lat."""
    R = 20037508.342789244
    lon = x / R * 180.0
    lat = math.degrees(2 * math.atan(math.exp(y / R * math.pi)) - math.pi / 2)
    return lon, lat


def ms_epoch_to_date(ms: int | None) -> str | None:
    """Convert ArcGIS millisecond epoch to ISO date string."""
    if ms is None:
        return None
    try:
        return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
    except (OSError, OverflowError, ValueError):
        return None


# ── download ───────────────────────────────────────────────────────────────────

def fetch_all_permits(force: bool = False) -> list[dict]:
    if RAW_CACHE.exists() and not force:
        print(f"  Loading cached raw permits from {RAW_CACHE}")
        return json.loads(RAW_CACHE.read_text())

    all_features = []
    offset = 0
    print("  Downloading permits (property_business_association LIKE '%Central Eastside%')...")

    with httpx.Client(timeout=60) as client:
        while True:
            params = {
                "where": "property_business_association LIKE '%Central Eastside%'",
                "outFields": ",".join(FIELDS),
                "f": "json",
                "resultOffset": offset,
                "resultRecordCount": PAGE_SIZE,
            }
            r = client.get(PERMITS_URL, params=params)
            r.raise_for_status()
            data = r.json()

            if "error" in data:
                raise RuntimeError(f"ArcGIS error: {data['error']}")

            batch = data.get("features", [])
            all_features.extend(batch)
            print(f"    offset={offset}, got {len(batch)}, total so far={len(all_features)}")

            if not data.get("exceededTransferLimit") or len(batch) < PAGE_SIZE:
                break
            offset += len(batch)

    RAW_CACHE.write_text(json.dumps(all_features))
    print(f"  Cached {len(all_features)} raw features to {RAW_CACHE}")
    return all_features


# ── spatial filter ─────────────────────────────────────────────────────────────

def load_ceid_polygon():
    data = json.loads(CEID_GEOJSON.read_text())
    return shape(data["features"][0]["geometry"])


def features_to_rows(features: list[dict], ceid_poly) -> tuple[list[dict], dict]:
    rows = []
    seen_permits: set[str] = set()
    stats = {
        "total": len(features),
        "no_coords": 0,
        "outside_ceid": 0,
        "duplicates": 0,
        "loaded": 0,
    }

    for f in features:
        a = f.get("attributes", {})

        x = a.get("web_merc_x")
        y = a.get("web_merc_y")

        if x is None or y is None or x == 0 or y == 0:
            stats["no_coords"] += 1
            geom_wkt = None
            lon, lat = None, None
        else:
            lon, lat = webmerc_to_wgs84(x, y)
            pt = Point(lon, lat)
            if not ceid_poly.buffer(0.002).contains(pt):
                stats["outside_ceid"] += 1
                continue
            geom_wkt = f"POINT({lon} {lat})"

        # valuation: prefer final, fall back to submitted
        valuation = a.get("building_final_valuation") or a.get("building_submitted_valuation")

        permit_number = str(a.get("folder_number") or "")
        if permit_number in seen_permits:
            stats["duplicates"] += 1
            continue
        seen_permits.add(permit_number)

        rows.append({
            "permit_number": permit_number,
            "parcel_id": a.get("property_r_number"),
            "issue_date": ms_epoch_to_date(a.get("issued_date")),
            "application_date": ms_epoch_to_date(a.get("in_date")),
            "final_date": ms_epoch_to_date(a.get("final_date")),
            "work_type": a.get("work_type"),
            "sub_type": a.get("sub_type"),
            "work_description": a.get("description"),
            "valuation": float(valuation) if valuation else None,
            "status": a.get("status"),
            "address": a.get("property_address"),
            "geometry_wkt": geom_wkt,
        })
        stats["loaded"] += 1

    return rows, stats


# ── DuckDB load ────────────────────────────────────────────────────────────────

def init_db(con: duckdb.DuckDBPyConnection) -> None:
    con.execute("INSTALL spatial; LOAD spatial;")


def create_permits_table(con: duckdb.DuckDBPyConnection, rows: list[dict]) -> None:
    con.execute("DROP TABLE IF EXISTS permits")
    con.execute("""
        CREATE TABLE permits (
            permit_number    VARCHAR PRIMARY KEY,
            parcel_id        VARCHAR,
            issue_date       DATE,
            application_date DATE,
            final_date       DATE,
            work_type        VARCHAR,
            sub_type         VARCHAR,
            work_description VARCHAR,
            valuation        DOUBLE,
            status           VARCHAR,
            address          VARCHAR,
            geometry         GEOMETRY
        )
    """)

    # Insert in batches
    for row in rows:
        geom_expr = (
            f"ST_GeomFromText('{row['geometry_wkt']}')"
            if row["geometry_wkt"]
            else "NULL"
        )
        con.execute(
            f"""
            INSERT INTO permits VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, {geom_expr})
            """,
            [
                row["permit_number"],
                row["parcel_id"],
                row["issue_date"],
                row["application_date"],
                row["final_date"],
                row["work_type"],
                row["sub_type"],
                row["work_description"],
                row["valuation"],
                row["status"],
                row["address"],
            ],
        )


# ── main ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    force = "--force" in sys.argv
    print("==> 02_permits.py")

    if not CEID_GEOJSON.exists():
        print("ERROR: ceid.geojson not found — run 01_geometries.py first")
        sys.exit(1)

    ceid_poly = load_ceid_polygon()
    features = fetch_all_permits(force=force)
    rows, stats = features_to_rows(features, ceid_poly)

    print(f"  Stats: total={stats['total']}, duplicates={stats['duplicates']}, "
          f"no_coords={stats['no_coords']}, outside_ceid={stats['outside_ceid']}, "
          f"loaded={stats['loaded']}")

    print(f"  Opening DuckDB at {DB_PATH}")
    con = duckdb.connect(str(DB_PATH))
    init_db(con)
    create_permits_table(con, rows)

    # Summary
    count = con.execute("SELECT COUNT(*) FROM permits").fetchone()[0]
    wt = con.execute("SELECT work_type, COUNT(*) n FROM permits GROUP BY work_type ORDER BY n DESC").fetchall()
    st = con.execute("SELECT sub_type, COUNT(*) n FROM permits GROUP BY sub_type ORDER BY n DESC").fetchall()
    date_range = con.execute("SELECT MIN(issue_date), MAX(issue_date) FROM permits").fetchone()
    null_geom = con.execute("SELECT COUNT(*) FROM permits WHERE geometry IS NULL").fetchone()[0]

    print(f"\n  Permits loaded: {count}")
    print(f"  Date range: {date_range[0]} – {date_range[1]}")
    print(f"  Null geometry: {null_geom}")
    print(f"  work_type breakdown: {dict(wt)}")
    print(f"  sub_type breakdown (top 10): {dict(st[:10])}")

    con.close()
    print("  Done.")
