"""DuckDB connection helpers for the CEID backend."""

from pathlib import Path
from typing import Any

import duckdb

ROOT = Path(__file__).parent.parent.parent
DB_PATH = ROOT / "data" / "ceid.duckdb"

# Spatial types to exclude from the schema (not queryable as plain values)
_SKIP_TYPES = {"GEOMETRY"}


def get_connection() -> duckdb.DuckDBPyConnection:
    """Return a read-only DuckDB connection. Caller is responsible for closing."""
    con = duckdb.connect(str(DB_PATH), read_only=True)
    con.execute("LOAD spatial;")
    return con


def get_schema() -> dict[str, list[dict[str, str]]]:
    """
    Introspect ceid.duckdb and return whitelisted table/column metadata.

    Returns a dict mapping table name → list of {name, type} dicts.
    Geometry columns are included with type GEOMETRY so the LLM knows they exist.
    """
    WHITELISTED_TABLES = {"parcels", "assessments", "permits", "employment", "geographies"}

    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        con.execute("LOAD spatial;")
        tables = con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"
        ).fetchall()

        schema: dict[str, list[dict[str, str]]] = {}
        for (table_name,) in tables:
            if table_name not in WHITELISTED_TABLES:
                continue
            cols = con.execute(
                f"SELECT column_name, data_type FROM information_schema.columns "
                f"WHERE table_name = '{table_name}' ORDER BY ordinal_position"
            ).fetchall()
            schema[table_name] = [{"name": col, "type": dtype} for col, dtype in cols]
    finally:
        con.close()

    return schema
