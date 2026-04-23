"""
SQL validator for LLM-generated queries.
  validate(sql) -> (cleaned_sql, None) | (None, error_message)
"""

from __future__ import annotations

import re
import sqlglot
import sqlglot.expressions as exp

ALLOWED_TABLES = {"parcels", "assessments", "permits", "employment", "geographies"}

# Columns per table derived from the DuckDB schema
ALLOWED_COLUMNS: dict[str, set[str]] = {
    "permits": {
        "permit_number", "parcel_id", "issue_date", "application_date", "final_date",
        "work_type", "sub_type", "work_description", "valuation", "status",
        "address", "geometry",
    },
    "parcels": {
        "parcel_id", "address", "neighborhood", "in_ceid", "geometry", "land_area_sqft",
    },
    "assessments": {
        "parcel_id", "year", "assessed_value", "real_market_value",
        "land_value", "improvement_value", "tax_amount",
    },
    "employment": {
        "block_geoid", "year", "industry_sector", "total_jobs", "in_ceid",
    },
    "geographies": {
        "name", "type", "geometry",
    },
}

# DuckDB spatial functions that are safe to call
ALLOWED_SPATIAL_FUNCS = {"st_asgeojson", "st_geomfromtext", "st_within", "st_intersects", "st_distance"}

MAX_JOINS = 3


def validate(sql: str) -> tuple[str, None] | tuple[None, str]:
    """
    Parse and validate SQL. Returns (cleaned_sql, None) on success or (None, error) on failure.
    Injects LIMIT 10000 if not already present.
    """
    sql = sql.strip()
    if not sql:
        return None, "Empty query."

    # Reject obviously dangerous patterns before parsing
    lowered = sql.lower()
    dangerous = ["drop ", "delete ", "insert ", "update ", "create ", "alter ",
                 "truncate ", "attach ", "detach ", "pragma ", "copy ", "export "]
    for d in dangerous:
        if d in lowered:
            return None, f"Disallowed operation detected: {d.strip()}"

    # Parse with sqlglot (DuckDB dialect)
    try:
        statements = sqlglot.parse(sql, dialect="duckdb", error_level=sqlglot.ErrorLevel.RAISE)
    except sqlglot.errors.ParseError as e:
        return None, f"SQL parse error: {e}"

    if not statements or len(statements) != 1:
        return None, "Query must be a single SQL statement."

    stmt = statements[0]

    # Must be a SELECT
    if not isinstance(stmt, exp.Select):
        return None, f"Only SELECT queries are allowed (got {type(stmt).__name__})."

    # Check referenced tables
    referenced_tables = {
        t.name.lower()
        for t in stmt.find_all(exp.Table)
        if t.name
    }
    bad_tables = referenced_tables - ALLOWED_TABLES
    if bad_tables:
        return None, f"Query references disallowed table(s): {', '.join(sorted(bad_tables))}."

    # Build alias → table name map from FROM and JOIN clauses
    alias_map: dict[str, str] = {}
    for table in stmt.find_all(exp.Table):
        if table.alias:
            alias_map[table.alias.lower()] = table.name.lower()

    # Collect SELECT-level column aliases (e.g. "... AS av_rmv_gap")
    select_aliases: set[str] = set()
    for sel_expr in stmt.selects:
        if sel_expr.alias:
            select_aliases.add(sel_expr.alias.lower())

    # Check referenced columns (skip * and expressions without a table context)
    all_cols = set().union(*ALLOWED_COLUMNS.values())
    for col in stmt.find_all(exp.Column):
        col_name = col.name.lower() if col.name else None
        if not col_name or col_name == "*":
            continue
        # Skip references that are SELECT-level aliases (used in GROUP BY / ORDER BY)
        if col_name in select_aliases:
            continue
        table_ref = col.table.lower() if col.table else None
        if table_ref:
            # Resolve alias to real table name
            real_table = alias_map.get(table_ref, table_ref)
            allowed = ALLOWED_COLUMNS.get(real_table, set())
            if not allowed:
                # Unknown table ref — will be caught by table check above
                continue
            if col_name not in allowed:
                return None, f"Column '{col_name}' does not exist on table '{real_table}'."
        else:
            if col_name not in all_cols:
                return None, f"Unknown column '{col_name}'."

    # Count joins
    joins = list(stmt.find_all(exp.Join))
    if len(joins) > MAX_JOINS:
        return None, f"Query has {len(joins)} joins; maximum allowed is {MAX_JOINS}."

    # Inject LIMIT 10000 if absent
    if stmt.args.get("limit") is None:
        stmt = stmt.limit(10000)

    cleaned = stmt.sql(dialect="duckdb")
    return cleaned, None
