"""Tests for permits table and /schema endpoint."""

import pytest
from fastapi.testclient import TestClient

from app.db import get_connection, get_schema
from app.main import app

client = TestClient(app)

REQUIRED_COLUMNS = {
    "permit_number", "parcel_id", "issue_date", "application_date",
    "final_date", "work_type", "sub_type", "work_description",
    "valuation", "status", "address", "geometry",
}


def test_permits_table_exists():
    con = get_connection()
    try:
        tables = {r[0] for r in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema='main'"
        ).fetchall()}
        assert "permits" in tables
    finally:
        con.close()


def test_permits_row_count():
    con = get_connection()
    try:
        count = con.execute("SELECT COUNT(*) FROM permits").fetchone()[0]
        assert count > 0, "permits table is empty"
        assert count < 500_000, f"permits count {count} exceeds sanity bound"
    finally:
        con.close()


def test_permits_required_columns():
    con = get_connection()
    try:
        cols = {r[0] for r in con.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name='permits'"
        ).fetchall()}
        missing = REQUIRED_COLUMNS - cols
        assert not missing, f"Missing columns: {missing}"
    finally:
        con.close()


def test_schema_endpoint_includes_permits():
    r = client.get("/schema")
    assert r.status_code == 200
    data = r.json()
    assert "permits" in data
    col_names = {c["name"] for c in data["permits"]}
    assert "permit_number" in col_names
    assert "work_type" in col_names
    assert "sub_type" in col_names
    assert "issue_date" in col_names
