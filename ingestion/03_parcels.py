"""
Ingestion script 03: Download Multnomah County Taxlot Parcels for the CEID,
load parcels + current-year assessments into DuckDB.

Source:  services5.arcgis.com/.../Multnomah_County_Taxlot_Parcels/FeatureServer/0
Filter:  bounding-box pre-filter in ArcGIS query, then shapely intersect with CEID polygon.

Schema targets: PRD §5.1 (parcels), PRD §5.2 (assessments)

Field mapping:
  parcel_id        <- PROPID
  address          <- SITUSADDR
  neighborhood     <- spatial join to neighborhoods.geojson (greatest-overlap)
  in_ceid          <- True for all loaded rows (by definition)
  geometry         <- polygon rings from ArcGIS, stored as GEOMETRY
  land_area_sqft   <- SIZESQFT (from source) or computed from geometry
  assessed_value   <- ROLLM50   (Measure 50 capped AV)
  real_market_value<- ROLLLAND + ROLLIMP
  land_value       <- ROLLLAND
  improvement_value<- ROLLIMP
  tax_amount       <- not available in this layer; stored as NULL
  year             <- ROLLYEAR
"""

import json
import sys
from pathlib import Path

import duckdb
import httpx
from shapely.geometry import shape, mapping
from shapely.ops import transform
import shapely.wkt

ROOT = Path(__file__).parent.parent
DB_PATH = ROOT / "data" / "ceid.duckdb"
CEID_GEOJSON = ROOT / "data" / "geometries" / "ceid.geojson"
NEIGHBORHOODS_GEOJSON = ROOT / "data" / "geometries" / "neighborhoods.geojson"
RAW_DIR = ROOT / "data" / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)
RAW_CACHE = RAW_DIR / "parcels_raw.json"

PARCELS_URL = (
    "https://services5.arcgis.com/x7DNZL1YqNQVNykA/arcgis/rest/services/"
    "Multnomah_County_Taxlot_Parcels/FeatureServer/0/query"
)
PAGE_SIZE = 2000

# CEID bounding box in WGS84 (slightly expanded for edge parcels)
CEID_BBOX = "-122.670,45.499,-122.652,45.531"

FIELDS = "PROPID,MAPTAXLOT,SITUSADDR,ROLLYEAR,ROLLLAND,ROLLIMP,ROLLM50,SIZESQFT"


# ── download ───────────────────────────────────────────────────────────────────

def fetch_all_parcels(force: bool = False) -> list[dict]:
    if RAW_CACHE.exists() and not force:
        print(f"  Loading cached raw parcels from {RAW_CACHE}")
        return json.loads(RAW_CACHE.read_text())

    all_features = []
    offset = 0
    print("  Downloading parcels (CEID bounding box)...")

    with httpx.Client(timeout=60) as client:
        while True:
            params = {
                "geometry": CEID_BBOX,
                "geometryType": "esriGeometryEnvelope",
                "inSR": "4326",
                "spatialRel": "esriSpatialRelIntersects",
                "outFields": FIELDS,
                "outSR": "4326",
                "returnGeometry": "true",
                "f": "json",
                "resultOffset": offset,
                "resultRecordCount": PAGE_SIZE,
            }
            r = client.get(PARCELS_URL, params=params)
            r.raise_for_status()
            data = r.json()

            if "error" in data:
                raise RuntimeError(f"ArcGIS error: {data['error']}")

            batch = data.get("features", [])
            all_features.extend(batch)
            print(f"    offset={offset}, got {len(batch)}, total={len(all_features)}")

            if not data.get("exceededTransferLimit") or len(batch) < PAGE_SIZE:
                break
            offset += len(batch)

    RAW_CACHE.write_text(json.dumps(all_features))
    print(f"  Cached {len(all_features)} raw features")
    return all_features


# ── geometry helpers ───────────────────────────────────────────────────────────

def esri_rings_to_shapely(rings: list[list]) -> object:
    """Convert ArcGIS ring list to shapely Polygon/MultiPolygon."""
    if not rings:
        return None
    try:
        if len(rings) == 1:
            from shapely.geometry import Polygon
            return Polygon(rings[0])
        else:
            # Classify shells (CCW) vs holes (CW) by signed area
            from shapely.geometry import Polygon, MultiPolygon
            import shapely.ops
            polys = []
            for ring in rings:
                poly = Polygon(ring)
                if poly.is_valid and poly.area > 0:
                    polys.append(poly)
            if not polys:
                return None
            return shapely.ops.unary_union(polys)
    except Exception:
        return None


def assign_neighborhood(parcel_geom, neighborhood_shapes: list[tuple]) -> str | None:
    """Return the neighborhood name with greatest intersection area with the parcel."""
    best_name, best_area = None, 0.0
    for name, nb_geom in neighborhood_shapes:
        try:
            inter = parcel_geom.intersection(nb_geom)
            if inter.area > best_area:
                best_area = inter.area
                best_name = name
        except Exception:
            continue
    return best_name


# ── spatial filter & row building ──────────────────────────────────────────────

def build_rows(
    features: list[dict],
    ceid_poly,
    neighborhood_shapes: list[tuple],
) -> tuple[list[dict], list[dict], dict]:
    parcel_rows = []
    assessment_rows = []
    stats = {
        "total": len(features),
        "outside_ceid": 0,
        "null_geometry": 0,
        "null_propid": 0,
        "zero_av": 0,
        "loaded": 0,
    }

    seen: set[str] = set()

    for f in features:
        a = f.get("attributes", {})
        esri_geom = f.get("geometry", {})

        prop_id = a.get("PROPID")
        if not prop_id:
            stats["null_propid"] += 1
            continue
        if prop_id in seen:
            continue
        seen.add(prop_id)

        rings = esri_geom.get("rings", []) if esri_geom else []
        parcel_shape = esri_rings_to_shapely(rings)

        if parcel_shape is None or parcel_shape.is_empty:
            stats["null_geometry"] += 1
            continue

        # Spatial filter: must intersect CEID polygon
        if not ceid_poly.intersects(parcel_shape):
            stats["outside_ceid"] += 1
            continue

        # Area
        sqft = a.get("SIZESQFT") or 0
        if not sqft or sqft <= 0:
            # Approximate from geometry (degrees² → sqft, rough but consistent)
            sqft = round(parcel_shape.area * 1.196e7)  # 1 deg² ≈ 1.196e7 sqft at Portland lat

        # Neighborhood assignment
        neighborhood = assign_neighborhood(parcel_shape, neighborhood_shapes)

        # Situs address
        raw_addr = (a.get("SITUSADDR") or "").strip()
        address = raw_addr if raw_addr else None

        # AV / RMV
        rollm50 = a.get("ROLLM50") or 0
        rollland = a.get("ROLLLAND") or 0
        rollimp = a.get("ROLLIMP") or 0
        rollyear = a.get("ROLLYEAR") or 2025

        if rollm50 == 0:
            stats["zero_av"] += 1  # note but don't drop (govt/exempt parcels)

        parcel_rows.append({
            "parcel_id": prop_id,
            "address": address,
            "neighborhood": neighborhood,
            "in_ceid": True,
            "geometry_wkt": parcel_shape.wkt,
            "land_area_sqft": float(sqft),
        })

        assessment_rows.append({
            "parcel_id": prop_id,
            "year": int(rollyear),
            "assessed_value": float(rollm50),
            "real_market_value": float(rollland + rollimp),
            "land_value": float(rollland),
            "improvement_value": float(rollimp),
            "tax_amount": None,
        })

        stats["loaded"] += 1

    return parcel_rows, assessment_rows, stats


# ── DuckDB load ────────────────────────────────────────────────────────────────

def load_into_db(
    con: duckdb.DuckDBPyConnection,
    parcel_rows: list[dict],
    assessment_rows: list[dict],
) -> None:
    con.execute("DROP TABLE IF EXISTS assessments")
    con.execute("DROP TABLE IF EXISTS parcels")

    con.execute("""
        CREATE TABLE parcels (
            parcel_id      VARCHAR PRIMARY KEY,
            address        VARCHAR,
            neighborhood   VARCHAR,
            in_ceid        BOOLEAN,
            geometry       GEOMETRY,
            land_area_sqft DOUBLE
        )
    """)

    con.execute("""
        CREATE TABLE assessments (
            parcel_id         VARCHAR,
            year              INTEGER,
            assessed_value    DOUBLE,
            real_market_value DOUBLE,
            land_value        DOUBLE,
            improvement_value DOUBLE,
            tax_amount        DOUBLE,
            PRIMARY KEY (parcel_id, year)
        )
    """)

    print(f"  Inserting {len(parcel_rows)} parcels...")
    for row in parcel_rows:
        con.execute(
            f"INSERT INTO parcels VALUES (?, ?, ?, ?, ST_GeomFromText(?), ?)",
            [row["parcel_id"], row["address"], row["neighborhood"],
             row["in_ceid"], row["geometry_wkt"], row["land_area_sqft"]],
        )

    print(f"  Inserting {len(assessment_rows)} assessment rows...")
    for row in assessment_rows:
        con.execute(
            "INSERT INTO assessments VALUES (?, ?, ?, ?, ?, ?, ?)",
            [row["parcel_id"], row["year"], row["assessed_value"],
             row["real_market_value"], row["land_value"],
             row["improvement_value"], row["tax_amount"]],
        )


# ── main ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    force = "--force" in sys.argv
    print("==> 03_parcels.py")

    for path, name in [(CEID_GEOJSON, "ceid.geojson"), (NEIGHBORHOODS_GEOJSON, "neighborhoods.geojson")]:
        if not path.exists():
            print(f"ERROR: {name} not found — run 01_geometries.py first")
            sys.exit(1)

    ceid_poly = shape(json.loads(CEID_GEOJSON.read_text())["features"][0]["geometry"])

    nb_data = json.loads(NEIGHBORHOODS_GEOJSON.read_text())
    neighborhood_shapes = [
        (f["properties"].get("NAME", ""), shape(f["geometry"]))
        for f in nb_data["features"]
        if f.get("geometry")
    ]
    print(f"  Loaded {len(neighborhood_shapes)} neighborhood polygons")

    features = fetch_all_parcels(force=force)
    parcel_rows, assessment_rows, stats = build_rows(features, ceid_poly, neighborhood_shapes)

    print(f"  Stats: total={stats['total']}, outside_ceid={stats['outside_ceid']}, "
          f"null_geom={stats['null_geometry']}, null_propid={stats['null_propid']}, "
          f"zero_av={stats['zero_av']}, loaded={stats['loaded']}")

    con = duckdb.connect(str(DB_PATH))
    con.execute("LOAD spatial;")
    load_into_db(con, parcel_rows, assessment_rows)

    # Summary stats
    p_count = con.execute("SELECT COUNT(*) FROM parcels").fetchone()[0]
    a_count = con.execute("SELECT COUNT(*) FROM assessments").fetchone()[0]
    nb_dist = con.execute(
        "SELECT neighborhood, COUNT(*) n FROM parcels GROUP BY neighborhood ORDER BY n DESC LIMIT 6"
    ).fetchall()
    av_stats = con.execute(
        "SELECT MIN(assessed_value), MAX(assessed_value), AVG(assessed_value) FROM assessments"
    ).fetchone()
    rmv_stats = con.execute(
        "SELECT MIN(real_market_value), MAX(real_market_value), AVG(real_market_value) FROM assessments"
    ).fetchone()
    null_geom = con.execute("SELECT COUNT(*) FROM parcels WHERE geometry IS NULL").fetchone()[0]
    join_check = con.execute(
        "SELECT COUNT(*) FROM parcels p JOIN assessments a ON p.parcel_id = a.parcel_id"
    ).fetchone()[0]

    print(f"\n  Parcels loaded:     {p_count}")
    print(f"  Assessments loaded: {a_count}")
    print(f"  Null geometry:      {null_geom}")
    print(f"  Join check (p⋈a):   {join_check}")
    print(f"  AV range:  ${av_stats[0]:,.0f} – ${av_stats[1]:,.0f}  (avg ${av_stats[2]:,.0f})")
    print(f"  RMV range: ${rmv_stats[0]:,.0f} – ${rmv_stats[1]:,.0f}  (avg ${rmv_stats[2]:,.0f})")
    print(f"  Neighborhood breakdown (top 6):")
    for name, cnt in nb_dist:
        print(f"    {name}: {cnt}")

    con.close()
    print("  Done.")
