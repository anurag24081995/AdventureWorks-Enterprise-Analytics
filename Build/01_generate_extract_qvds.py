"""
Tier 1 - EXTRACT layer generator (offline / engine-less)
=========================================================
Produces one raw QVD per AdventureWorksDW source table in Data/1_Extract, typed
exactly as the SQL DDL (Docs/instawdbdw.sql) declares it.

This is the offline twin of Scripts/01_Extract.qvs: both produce the same
"Raw_<Table>.qvd" contract, so the Transform tier does not care which one ran.

  * Source  : Microsoft sql-server-samples / AdventureWorksDW (MIT licence)
              pipe-delimited, UTF-8, headerless CSV
  * Schema  : parsed from the CREATE TABLE statements in the DDL
  * BLOBs   : varbinary(max) columns (photos / images) are dropped at extract,
              they have no analytical value and bloat the QVD 10x
  * Nulls   : empty strings are stored as real NULLs (not '')

Usage:  python -I Build/01_generate_extract_qvds.py
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
import time
from pathlib import Path

import pandas as pd
from pyqvd import QvdTable

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "Data" / "0_Source"
OUT = ROOT / "Data" / "1_Extract"
DDL = ROOT / "Docs" / "instawdbdw.sql"

TABLES = [
    "DimAccount", "DimCurrency", "DimCustomer", "DimDate", "DimDepartmentGroup",
    "DimEmployee", "DimGeography", "DimOrganization", "DimProduct",
    "DimProductCategory", "DimProductSubcategory", "DimPromotion", "DimReseller",
    "DimSalesReason", "DimSalesTerritory", "DimScenario",
    "FactCallCenter", "FactCurrencyRate", "FactFinance", "FactInternetSales",
    "FactInternetSalesReason", "FactProductInventory", "FactResellerSales",
    "FactSalesQuota", "FactSurveyResponse",
]

INT_TYPES = {"int", "smallint", "tinyint", "bigint", "bit"}
NUM_TYPES = {"money", "float", "decimal", "numeric", "real", "smallmoney"}
DATE_TYPES = {"date", "datetime", "datetime2", "smalldatetime"}


def parse_ddl(path: Path) -> dict[str, list[tuple[str, str]]]:
    """Return {table: [(column, sqltype), ...]} from CREATE TABLE blocks."""
    sql = path.read_text(encoding="utf-8", errors="replace")
    schema: dict[str, list[tuple[str, str]]] = {}
    for m in re.finditer(r"CREATE TABLE \[dbo\]\.\[(\w+)\]\((.*?)\n\s*(?:CONSTRAINT|\) ON)", sql, re.S):
        cols = re.findall(r"^\s*\[(\w+)\]\s+\[(\w+)\]", m.group(2), re.M)
        schema[m.group(1)] = cols
    return schema


def to_typed(series: pd.Series, sqltype: str) -> pd.Series:
    s = series.replace("", None)
    if sqltype in INT_TYPES:
        return pd.to_numeric(s, errors="raise").astype("Int64")
    if sqltype in NUM_TYPES:
        return pd.to_numeric(s, errors="raise").astype("float64")
    if sqltype in DATE_TYPES:
        ts = pd.to_datetime(s, format="mixed", errors="raise")
        # All AdventureWorks datetimes are midnight -> store as true Qlik dates
        if (ts.dropna().dt.normalize() == ts.dropna()).all():
            return ts.map(lambda x: x.date() if pd.notna(x) else None).astype(object)
        return ts
    return s.astype(object)


def write_schema_metadata(schema: dict[str, list[tuple[str, str]]]) -> Path:
    """Emit Scripts/Config/SourceSchema.txt - drives the meta-data driven Qlik extract."""
    target = ROOT / "Scripts" / "Config" / "SourceSchema.txt"
    target.parent.mkdir(parents=True, exist_ok=True)
    lines = ["Table|Position|FieldName|SqlType|Keep"]
    for tbl in TABLES:
        for pos, (col, typ) in enumerate(schema[tbl], start=1):
            lines.append(f"{tbl}|{pos}|{col}|{typ}|{0 if typ == 'varbinary' else 1}")
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    schema = parse_ddl(DDL)
    print(f"Schema metadata -> {write_schema_metadata(schema)}")
    if "--schema-only" in sys.argv:
        return 0
    manifest = []
    for tbl in TABLES:
        t0 = time.perf_counter()
        cols = schema[tbl]
        df = pd.read_csv(SRC / f"{tbl}.csv", sep="|", header=None, dtype=str,
                         keep_default_na=False, quoting=3, encoding="utf-8")
        if df.shape[1] != len(cols):
            raise SystemExit(f"{tbl}: {df.shape[1]} fields in file vs {len(cols)} in DDL")
        df.columns = [c for c, _ in cols]
        keep = [(c, t) for c, t in cols if t != "varbinary"]
        df = pd.DataFrame({c: to_typed(df[c], t) for c, t in keep})
        target = OUT / f"Raw_{tbl}.qvd"
        QvdTable.from_pandas(df).to_qvd(str(target))
        # read-back verification: row & column parity
        chk = QvdTable.from_qvd(str(target))
        assert chk.shape == df.shape, f"{tbl}: QVD read-back mismatch {chk.shape} vs {df.shape}"
        secs = time.perf_counter() - t0
        manifest.append({"table": tbl, "qvd": target.name, "rows": int(df.shape[0]),
                         "fields": int(df.shape[1]), "bytes": target.stat().st_size,
                         "dropped_blob_fields": [c for c, t in cols if t == "varbinary"],
                         "seconds": round(secs, 2)})
        print(f"  {target.name:<38} {df.shape[0]:>9,} rows  {df.shape[1]:>3} fields  {secs:6.1f}s")
    (OUT / "_extract_manifest.json").write_text(json.dumps(
        {"generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
         "source": "microsoft/sql-server-samples AdventureWorksDW", "tables": manifest}, indent=2))
    print(f"Done: {len(manifest)} QVDs -> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
