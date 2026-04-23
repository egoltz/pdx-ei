import json

from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_ceid_geojson():
    r = client.get("/geometries/ceid")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/geo+json")
    data = r.json()
    assert data["type"] == "FeatureCollection"
    assert len(data["features"]) >= 1
    feat = data["features"][0]
    assert feat["geometry"]["type"] in ("Polygon", "MultiPolygon")
    # Verify bounding box is roughly SE Portland
    coords = feat["geometry"]["coordinates"][0]
    lons = [c[0] for c in coords]
    lats = [c[1] for c in coords]
    assert -122.7 < min(lons) < -122.6, "CEID should be in SE Portland longitude range"
    assert 45.49 < min(lats) < 45.54, "CEID should be in SE Portland latitude range"


def test_neighborhoods_geojson():
    r = client.get("/geometries/neighborhoods")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/geo+json")
    data = r.json()
    assert data["type"] == "FeatureCollection"
    assert len(data["features"]) >= 100
    # All features should have geometry
    for feat in data["features"]:
        assert feat["geometry"] is not None
        assert feat["geometry"]["type"] in ("Polygon", "MultiPolygon")
