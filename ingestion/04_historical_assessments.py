"""
Ingestion script 04: Load historical assessment CSVs into the assessments table.

This script is a STUB. It expects CSV files in data/historical_assessments/ with
columns: parcel_id, year, assessed_value, real_market_value, land_value,
         improvement_value, tax_amount

Populate those CSVs manually from the MultcoPropTax scraping workflow, then
re-run this script. Rows are upserted (deduplicating on parcel_id + year).

If no CSVs are present the script exits cleanly — running make ingest without
historical data is safe.
"""

import csv
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).parent.parent
DB_PATH = ROOT / "data" / "ceid.duckdb"
CSV_DIR = ROOT / "data" / "historical_assessments"

REQUIRED_COLS = {
    "parcel_id", "year", "assessed_value", "real_market_value",
    "land_value", "improvement_value", "tax_amount",
}


def load_csv(path: Path, con: duckdb.DuckDBPyConnection) -> int:
    rows_loaded = 0
    rows_skipped = 0

    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        cols = set(reader.fieldnames or [])
        missing = REQUIRED_COLS - cols
        if missing:
            print(f"  SKIP {path.name}: missing columns {missing}")
            return 0

        for row in reader:
            try:
                con.execute(
                    """
                    INSERT INTO assessments
                        (parcel_id, year, assessed_value, real_market_value,
                         land_value, improvement_value, tax_amount)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT (parcel_id, year) DO UPDATE SET
                        assessed_value    = excluded.assessed_value,
                        real_market_value = excluded.real_market_value,
                        land_value        = excluded.land_value,
                        improvement_value = excluded.improvement_value,
                        tax_amount        = excluded.tax_amount
                    """,
                    [
                        row["parcel_id"],
                        int(row["year"]),
                        float(row["assessed_value"] or 0),
                        float(row["real_market_value"] or 0),
                        float(row["land_value"] or 0),
                        float(row["improvement_value"] or 0),
                        float(row["tax_amount"]) if row.get("tax_amount") else None,
                    ],
                )
                rows_loaded += 1
            except Exception as e:
                rows_skipped += 1
                if rows_skipped <= 3:
                    print(f"  WARN row skipped ({path.name}): {e}")

    return rows_loaded


if __name__ == "__main__":
    print("==> 04_historical_assessments.py")

    if not CSV_DIR.exists() or not list(CSV_DIR.glob("*.csv")):
        print("  No historical assessment files found in data/historical_assessments/ — skipping.")
        print("  To add historical data: place CSVs with columns")
        print("  (parcel_id, year, assessed_value, real_market_value,")
        print("   land_value, improvement_value, tax_amount) in that directory")
        print("  then re-run this script.")
        sys.exit(0)

    csv_files = sorted(CSV_DIR.glob("*.csv"))
    print(f"  Found {len(csv_files)} CSV file(s): {[f.name for f in csv_files]}")

    con = duckdb.connect(str(DB_PATH))
    con.execute("LOAD spatial;")

    total = 0
    for csv_path in csv_files:
        n = load_csv(csv_path, con)
        print(f"  {csv_path.name}: {n} rows loaded/updated")
        total += n

    years = con.execute(
        "SELECT DISTINCT year FROM assessments ORDER BY year"
    ).fetchall()
    print(f"  Assessment years now in DB: {[r[0] for r in years]}")
    print(f"  Total rows upserted: {total}")

    con.close()
    print("  Done.")
