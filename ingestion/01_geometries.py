"""
Ingestion script 01: Download CEID boundary and neighborhood boundaries.

Sources:
  - Business Districts layer: portlandmaps.com/od/rest/services/COP_OpenData_Boundary/MapServer/11
  - Neighborhood Boundaries layer: portlandmaps.com/od/rest/services/COP_OpenData_Boundary/MapServer/3

Outputs (committed to repo):
  - data/geometries/ceid.geojson
  - data/geometries/neighborhoods.geojson
"""

import json
import os
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).parent.parent
OUT_DIR = ROOT / "data" / "geometries"
OUT_DIR.mkdir(parents=True, exist_ok=True)

BUSINESS_DISTRICTS_URL = (
    "https://www.portlandmaps.com/od/rest/services/COP_OpenData_Boundary/MapServer/11/query"
)
NEIGHBORHOODS_URL = (
    "https://www.portlandmaps.com/od/rest/services/COP_OpenData_Boundary/MapServer/3/query"
)

CEID_NAME = "Central Eastside Industrial Council"


def arcgis_to_geojson_geometry(esri_geom: dict, geom_type: str) -> dict:
    """Convert ArcGIS JSON geometry to GeoJSON geometry."""
    if geom_type == "esriGeometryPolygon":
        rings = esri_geom.get("rings", [])
        if len(rings) == 1:
            return {"type": "Polygon", "coordinates": rings}
        return {"type": "MultiPolygon", "coordinates": [[r] for r in rings]}
    raise ValueError(f"Unsupported geometry type: {geom_type}")


def fetch_all_features(url: str, where: str = "1=1", out_fields: str = "*") -> list[dict]:
    """Paginate through an ArcGIS FeatureService layer and return all features."""
    features = []
    offset = 0
    page_size = 500

    with httpx.Client(timeout=60) as client:
        while True:
            params = {
                "where": where,
                "outFields": out_fields,
                "outSR": "4326",
                "returnGeometry": "true",
                "f": "json",
                "resultOffset": offset,
                "resultRecordCount": page_size,
            }
            r = client.get(url, params=params)
            r.raise_for_status()
            data = r.json()

            if "error" in data:
                raise RuntimeError(f"ArcGIS error: {data['error']}")

            batch = data.get("features", [])
            features.extend(batch)

            if not data.get("exceededTransferLimit") or len(batch) < page_size:
                break
            offset += len(batch)

    return features


def esri_features_to_geojson(features: list[dict], geom_type: str) -> dict:
    """Convert list of ArcGIS features to a GeoJSON FeatureCollection."""
    geojson_features = []
    for f in features:
        attrs = f.get("attributes", {})
        esri_geom = f.get("geometry")
        if esri_geom is None:
            continue
        try:
            geom = arcgis_to_geojson_geometry(esri_geom, geom_type)
        except ValueError as e:
            print(f"  Skipping feature (geometry error): {e}")
            continue
        geojson_features.append({
            "type": "Feature",
            "geometry": geom,
            "properties": {k: v for k, v in attrs.items() if v != "<Null>" and v is not None},
        })
    return {"type": "FeatureCollection", "features": geojson_features}


def download_ceid(force: bool = False) -> None:
    out_path = OUT_DIR / "ceid.geojson"
    if out_path.exists() and not force:
        print(f"  ceid.geojson already exists — skipping (use force=True to re-download)")
        return

    print("  Fetching Business Districts layer...")
    features = fetch_all_features(BUSINESS_DISTRICTS_URL)
    print(f"  Got {len(features)} business district features")

    ceid_features = [
        f for f in features
        if f.get("attributes", {}).get("NAME") == CEID_NAME
    ]
    if not ceid_features:
        names = [f["attributes"].get("NAME") for f in features[:10]]
        raise RuntimeError(
            f"Could not find '{CEID_NAME}' in Business Districts layer. "
            f"Sample names: {names}"
        )

    print(f"  Found CEID feature: {ceid_features[0]['attributes']}")

    geojson = esri_features_to_geojson(ceid_features, "esriGeometryPolygon")
    out_path.write_text(json.dumps(geojson, indent=2))
    print(f"  Wrote {out_path}")

    # Verify bounding box roughly covers SE Portland
    coords = geojson["features"][0]["geometry"]["coordinates"][0]
    lons = [c[0] for c in coords]
    lats = [c[1] for c in coords]
    print(f"  Bounding box: lon [{min(lons):.4f}, {max(lons):.4f}], lat [{min(lats):.4f}, {max(lats):.4f}]")


def download_neighborhoods(force: bool = False) -> None:
    out_path = OUT_DIR / "neighborhoods.geojson"
    if out_path.exists() and not force:
        print(f"  neighborhoods.geojson already exists — skipping")
        return

    print("  Fetching Neighborhood Boundaries layer...")
    features = fetch_all_features(NEIGHBORHOODS_URL)
    print(f"  Got {len(features)} neighborhood features")

    geojson = esri_features_to_geojson(features, "esriGeometryPolygon")
    # Filter out any null-geometry features (already done in esri_features_to_geojson)
    n = len(geojson["features"])
    print(f"  {n} features with valid geometry")

    out_path.write_text(json.dumps(geojson, indent=2))
    print(f"  Wrote {out_path}")


if __name__ == "__main__":
    force = "--force" in sys.argv
    print("==> 01_geometries.py")
    print("  Downloading CEID boundary...")
    download_ceid(force=force)
    print("  Downloading neighborhood boundaries...")
    download_neighborhoods(force=force)
    print("  Done.")
