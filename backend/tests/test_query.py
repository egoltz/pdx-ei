"""Tests for POST /query — templates and LLM path."""

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.queries import QUERIES

client = TestClient(app)

TEMPLATES = list(QUERIES.keys())


@pytest.mark.parametrize("template", TEMPLATES)
def test_template_returns_results(template):
    with patch("app.main.generate_narrative", return_value="Test narrative."):
        r = client.post("/query", json={"template": template})
    assert r.status_code == 200
    data = r.json()
    assert data["error"] is None, f"Query error: {data['error']}"
    assert data["sql"], "sql field is empty"
    assert data["columns"], "columns is empty"
    assert len(data["rows"]) > 0, f"template '{template}' returned no rows"
    assert data["result_shape"] in (
        "time_series", "spatial_points", "spatial_polygons", "scalar", "table"
    )


def test_unknown_template_returns_400():
    r = client.post("/query", json={"template": "not_a_real_template"})
    assert r.status_code == 400


def test_freetext_valid_question_returns_data():
    valid_sql = "SELECT COUNT(*) AS cnt FROM permits"
    with (
        patch("app.main.generate_sql", return_value=valid_sql),
        patch("app.main.generate_narrative", return_value="There are many permits."),
    ):
        r = client.post("/query", json={"question": "How many permits are there?"})
    assert r.status_code == 200
    data = r.json()
    assert data["error"] is None
    assert data["sql"] is not None
    assert data["columns"] == ["cnt"]
    assert len(data["rows"]) == 1


def test_freetext_validator_rejects_bad_sql():
    bad_sql = "DROP TABLE permits"
    with patch("app.main.generate_sql", return_value=bad_sql):
        r = client.post("/query", json={"question": "destroy everything"})
    assert r.status_code == 200
    data = r.json()
    assert data["result_shape"] == "error"
    assert data["sql"] == bad_sql  # raw SQL still returned for display
    assert "Validation error" in data["error"]


def test_freetext_llm_error_returns_error_shape():
    with patch("app.main.generate_sql", side_effect=Exception("Ollama timeout")):
        r = client.post("/query", json={"question": "whatever"})
    assert r.status_code == 200
    data = r.json()
    assert data["result_shape"] == "error"
    assert "LLM error" in data["error"]


def test_freetext_unknown_table_rejected():
    sql = "SELECT * FROM secret_table"
    with patch("app.main.generate_sql", return_value=sql):
        r = client.post("/query", json={"question": "show secret data"})
    assert r.status_code == 200
    data = r.json()
    assert data["result_shape"] == "error"
    assert "Validation error" in data["error"]


def test_freetext_empty_question():
    r = client.post("/query", json={"question": ""})
    assert r.status_code == 200
    data = r.json()
    assert data["result_shape"] == "error"
