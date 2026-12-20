# AdventureWorks Enterprise Analytics for Qlik Sense

A multi-sheet Qlik Sense analytics solution built on Microsoft's open-source **AdventureWorksDW** sample. It covers sales, salesforce, customers, inventory, finance and operations.

It uses a three-tier QVD architecture. The data model has a concatenated link fact, a canonical calendar, signed GL roll-ups and hierarchies. All KPIs come from one expression library, and the whole front end is generated as code through the Qlik Engine API.

> **Status:** The source data and Tier-1 QVDs are generated, and all load scripts and visualization code are written. The `.qvf` is produced by running `Build/02_build_qlik_apps.py` against a signed-in Qlik Sense Desktop. That first Qlik reload has **not been run yet**.

---

## Highlights

* **3-tier QVD pipeline:** Extract → Transform → Model, all through one folder connection (`AW_Data`).
* **Metadata-driven extract:** one generic loop, driven by `SourceSchema.txt`, with full or incremental loads.
* **Concatenated link fact:** 8 business processes in one `Fact` table, distinguished by `FactType`. There are no synthetic keys and no loops.
* **Canonical calendar:** order, ship and due dates share one master calendar through a `DateBridge`.
* **As-of calendar:** gives true rolling-12 and prior rolling-12 trends.
* **Signed GL roll-up:** `HierarchyBelongsTo()` and the account operators (+ − ~) produce the whole P&L from leaf postings, with no hard-coded line formulas.
* **Hierarchies:** management, legal-entity, department and chart of accounts. Consolidation uses effective ownership, computed as `Exp(Sum(Log()))` along each entity's path.
* **Customer analytics:**
  * RFM segmentation, scored with `Fractile()`
  * cohort retention
  * new vs returning customers
  * income and order-value bands from `IntervalMatch`
* **Expression library:** each of the 82 governed KPIs is defined once and published both as a variable and as a master measure.
* **Front end as code:** 46 master dimensions and 9 sheets with 83 objects, built and validated through the Engine API.

## Sheets

| # | Sheet | # | Sheet |
|---|---|---|---|
| 1 | Executive Overview | 6 | Inventory Health |
| 2 | Sales Performance | 7 | Finance – P&L |
| 3 | Product & Profitability | 8 | Operations & Fulfilment |
| 4 | Customer Analytics | 9 | Data Model & Lineage |
| 5 | Reseller & Salesforce | | |

## Data model

```
 DIM_Product  DIM_Customer  DIM_Reseller  DIM_Employee ── BRG_EmployeeRollup
        \          |             |           /
 DIM_Promotion ── [ Fact ] ──────────────── DIM_Organization / DIM_DepartmentGroup
 DIM_Currency ───/  │  │  \                 DIM_Scenario
 DIM_SalesTerritory │  │   BRG_SalesReason  DIM_Account ── BRG_AccountRollup
                DateBridge
                    │
              MasterCalendar ── AsOfCalendar
```

`Fact` holds eight fact types: Internet Sales, Reseller Sales, Sales Quota, Inventory (month-end), Finance, Call Center, Survey and FX Rate.

## Quick start

**Requirements:** Python 3.11+, and Qlik Sense Desktop (signed in) or another Qlik Sense engine you can authenticate to.

```powershell
git clone <this-repo>
cd AdventureWorks_Qlik
pip install -r requirements.txt

python -I Build/00_download_source.py          # download source CSVs + DDL (≈ 81 MB)
python -I Build/01_generate_extract_qvds.py    # Tier-1 QVDs, generated offline
# start Qlik Sense Desktop and sign in, then:
python -I Build/02_build_qlik_apps.py          # build the 3 apps -> App/*.qvf + Docs/Build_Report.md
```

The builder also writes `Docs/Build_Report.md`. It lists the data model's tables and keys, flags any synthetic keys, reconciles model totals against the raw data and lists any chart calculation errors.

**Building without Python:** create a folder connection called `AW_Data` that points to this folder. Then paste each file from `Scripts/_Composed/` into its own app and reload them in this order: Extract → Transform → Model.

## Repository structure

```
.
├── README.md
├── requirements.txt
├── App/                         built .qvf files
├── Build/
│   ├── 00_download_source.py    download AdventureWorksDW CSVs + DDL
│   ├── 01_generate_extract_qvds.py  offline Tier-1 QVD writer + SourceSchema.txt
│   ├── 02_build_qlik_apps.py    Engine-API builder (apps, reloads, master items, sheets, validation)
│   ├── app_spec.py              master dimensions, master measures, sheet layouts
│   └── qlik_engine.py           minimal Engine JSON-RPC client
├── Data/
│   ├── 0_Source/                source CSVs          (git-ignored)
│   ├── 1_Extract/               Raw_*.qvd            (git-ignored)
│   └── 2_Transform/             DIM_/FACT_/BRG_*.qvd (git-ignored)
├── Docs/
│   ├── DOCUMENTATION.md         full technical documentation
│   └── instawdbdw.sql           source DDL
└── Scripts/
    ├── Config/                  00_Config.qvs, SourceSchema.txt, ExpressionLibrary.txt, DataDictionary.txt
    ├── Lib/SubRoutines.qvs      Log.*, Qvd.*, Util.*
    ├── 01_Extract.qvs
    ├── 02_Transform.qvs
    └── 03_Model/                10_Main … 90_Exit (one file per script tab)
```

## Documentation

The full design is in **[Docs/DOCUMENTATION.md](Docs/DOCUMENTATION.md)**: architecture, each tier, data model and keys, calendars, the expression library, sheets, build options, configuration, conventions, security, known limitations and how to extend the solution.

## Assumptions

* Sales amounts in the source are USD. FX rates are USD per one unit of the currency.
* Finance amounts are treated as being in each organisation's local currency, and are converted to USD at the monthly average rate.
* YTD and rolling-12 KPIs are anchored on 2013-11-30, the last month in which both sales channels have data.

## Data source and licence

The source data is **AdventureWorksDW** from [microsoft/sql-server-samples](https://github.com/microsoft/sql-server-samples), published under the MIT licence. Source CSVs and generated QVDs are not committed to this repository; recreate them with the scripts in `Build/`.
