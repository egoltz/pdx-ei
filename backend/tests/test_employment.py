"""Tests for employment table (PRD §5.4)."""

from app.db import get_connection


def test_employment_table_has_rows():
    con = get_connection()
    try:
        count = con.execute("SELECT COUNT(*) FROM employment").fetchone()[0]
        assert count > 0, "employment table is empty"
    finally:
        con.close()


def test_employment_spans_multiple_years():
    con = get_connection()
    try:
        years = con.execute(
            "SELECT COUNT(DISTINCT year) FROM employment"
        ).fetchone()[0]
        assert years >= 15, f"expected 15+ years of data, got {years}"
    finally:
        con.close()


def test_employment_spans_multiple_sectors():
    con = get_connection()
    try:
        sectors = con.execute(
            "SELECT COUNT(DISTINCT industry_sector) FROM employment"
        ).fetchone()[0]
        assert sectors >= 5, f"expected 5+ sectors, got {sectors}"
    finally:
        con.close()


def test_employment_all_in_ceid():
    con = get_connection()
    try:
        not_ceid = con.execute(
            "SELECT COUNT(*) FROM employment WHERE in_ceid = false"
        ).fetchone()[0]
        assert not_ceid == 0, f"{not_ceid} rows have in_ceid=false"
    finally:
        con.close()


def test_employment_multiple_blocks():
    con = get_connection()
    try:
        blocks = con.execute(
            "SELECT COUNT(DISTINCT block_geoid) FROM employment"
        ).fetchone()[0]
        assert blocks >= 30, f"expected 30+ CEID blocks, got {blocks}"
    finally:
        con.close()
