"""Tests for the SQL validator (Prompt 7)."""

import pytest
from app.validator import validate


def test_valid_simple_select():
    sql = "SELECT permit_number FROM permits"
    cleaned, err = validate(sql)
    assert err is None
    assert cleaned is not None
    assert "SELECT" in cleaned.upper()


def test_limit_injected_when_absent():
    sql = "SELECT permit_number FROM permits"
    cleaned, err = validate(sql)
    assert err is None
    assert "10000" in cleaned


def test_existing_limit_preserved():
    sql = "SELECT permit_number FROM permits LIMIT 5"
    cleaned, err = validate(sql)
    assert err is None
    assert "5" in cleaned


def test_rejects_drop_table():
    sql = "DROP TABLE permits"
    cleaned, err = validate(sql)
    assert cleaned is None
    assert err is not None


def test_rejects_delete():
    sql = "DELETE FROM permits WHERE 1=1"
    cleaned, err = validate(sql)
    assert cleaned is None
    assert err is not None


def test_rejects_insert():
    sql = "INSERT INTO permits (permit_number) VALUES ('X')"
    cleaned, err = validate(sql)
    assert cleaned is None
    assert err is not None


def test_rejects_unknown_table():
    sql = "SELECT * FROM users"
    cleaned, err = validate(sql)
    assert cleaned is None
    assert "users" in err


def test_rejects_multi_statement():
    sql = "SELECT 1; DROP TABLE permits"
    cleaned, err = validate(sql)
    assert cleaned is None
    assert err is not None


def test_accepts_join():
    sql = """SELECT a.parcel_id, a.assessed_value
FROM assessments a
JOIN parcels p ON a.parcel_id = p.parcel_id
WHERE a.year = 2025"""
    cleaned, err = validate(sql)
    assert err is None
    assert cleaned is not None


def test_accepts_group_by():
    sql = """SELECT CAST(EXTRACT(YEAR FROM issue_date) AS INTEGER) AS year, COUNT(*) AS cnt
FROM permits
GROUP BY year
ORDER BY year"""
    cleaned, err = validate(sql)
    assert err is None


def test_rejects_unknown_column_with_table_qualifier():
    sql = "SELECT permits.fake_col FROM permits"
    cleaned, err = validate(sql)
    assert cleaned is None
    assert "fake_col" in err


def test_empty_sql():
    cleaned, err = validate("")
    assert cleaned is None
    assert err is not None
