# Ingestion Scripts

One script per data source. Run in order via `make ingest`.

| Script | Source | PRD section |
|--------|--------|-------------|
| `01_geometries.py` | Portland COP_OpenData Business Districts + Neighborhood Boundaries | §4.4, §4.5 |
| `02_permits.py` | PortlandMaps Open Data Building Permit Details | §4.1 |
| `03_parcels.py` | Multnomah County Taxlot Parcels | §4.2 |
| `04_historical_assessments.py` | Manual CSVs from MultcoPropTax workflow | §4.2 |
| `05_employment.py` | LEHD LODES8 Oregon WAC files | §4.3 |

Scripts are idempotent. Raw downloads are cached in `data/raw/` (gitignored).
