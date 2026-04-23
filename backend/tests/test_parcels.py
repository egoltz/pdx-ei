"""Tests for parcels and assessments tables."""

from app.db import get_connection


def test_parcels_table_has_rows():
    con = get_connection()
    try:
        count = con.execute("SELECT COUNT(*) FROM parcels").fetchone()[0]
        assert count > 0, "parcels table is empty"
    finally:
        con.close()


def test_parcels_geometry_non_null():
    con = get_connection()
    try:
        null_count = con.execute(
            "SELECT COUNT(*) FROM parcels WHERE geometry IS NULL"
        ).fetchone()[0]
        assert null_count == 0, f"{null_count} parcels have null geometry"
    finally:
        con.close()


def test_parcels_in_ceid_true():
    con = get_connection()
    try:
        count = con.execute(
            "SELECT COUNT(*) FROM parcels WHERE in_ceid = true"
        ).fetchone()[0]
        assert count > 0, "no parcels have in_ceid = true"
    finally:
        con.close()


def test_assessments_has_current_year_rows():
    con = get_connection()
    try:
        count = con.execute("SELECT COUNT(*) FROM assessments").fetchone()[0]
        assert count > 0, "assessments table is empty"
        # Should have at least one year with substantial coverage
        max_count = con.execute(
            "SELECT MAX(cnt) FROM (SELECT year, COUNT(*) cnt FROM assessments GROUP BY year)"
        ).fetchone()[0]
        assert max_count > 100, f"max parcels in any year is only {max_count}"
    finally:
        con.close()


def test_parcels_assessments_join():
    con = get_connection()
    try:
        joined = con.execute(
            "SELECT COUNT(*) FROM parcels p JOIN assessments a ON p.parcel_id = a.parcel_id"
        ).fetchone()[0]
        assert joined > 0, "parcels and assessments tables do not join"
    finally:
        con.close()
