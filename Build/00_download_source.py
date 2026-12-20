"""
Download the AdventureWorksDW source CSVs and DDL from Microsoft's
sql-server-samples repository (MIT licence) into Data/0_Source and Docs/.

Usage:  python -I Build/00_download_source.py
"""
from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ("https://raw.githubusercontent.com/microsoft/sql-server-samples/master/"
        "samples/databases/adventure-works/data-warehouse-install-script/")
TABLES = [
    "DimAccount", "DimCurrency", "DimCustomer", "DimDate", "DimDepartmentGroup",
    "DimEmployee", "DimGeography", "DimOrganization", "DimProduct",
    "DimProductCategory", "DimProductSubcategory", "DimPromotion", "DimReseller",
    "DimSalesReason", "DimSalesTerritory", "DimScenario",
    "FactCallCenter", "FactCurrencyRate", "FactFinance", "FactInternetSales",
    "FactInternetSalesReason", "FactProductInventory", "FactResellerSales",
    "FactSalesQuota", "FactSurveyResponse",
]


def fetch(url: str, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(url, timeout=120) as r:
        target.write_bytes(r.read())
    print(f"  {target.relative_to(ROOT)}  ({target.stat().st_size:,} bytes)")


def main() -> int:
    fetch(BASE + "instawdbdw.sql", ROOT / "Docs" / "instawdbdw.sql")
    for t in TABLES:
        fetch(BASE + f"{t}.csv", ROOT / "Data" / "0_Source" / f"{t}.csv")
    print("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
