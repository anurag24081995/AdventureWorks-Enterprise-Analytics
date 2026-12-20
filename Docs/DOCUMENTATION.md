# AdventureWorks Enterprise Analytics — Technical Documentation

This document describes the design, data model, load logic, KPI library and build process of the AdventureWorks Enterprise Analytics Qlik Sense solution. It is written for Qlik developers and data engineers who will maintain or extend it.

---

## Contents

1. [Overview](#1-overview)
2. [Source data](#2-source-data)
3. [Architecture](#3-architecture)
4. [Tier 1 – Extract](#4-tier-1--extract)
5. [Tier 2 – Transform](#5-tier-2--transform)
6. [Tier 3 – Data model](#6-tier-3--data-model)
7. [Calendars](#7-calendars)
8. [Expression library and master items](#8-expression-library-and-master-items)
9. [Sheets](#9-sheets)
10. [Build and deployment](#10-build-and-deployment)
11. [Configuration reference](#11-configuration-reference)
12. [Conventions](#12-conventions)
13. [Security](#13-security)
14. [Assumptions and known limitations](#14-assumptions-and-known-limitations)
15. [Extending the solution](#15-extending-the-solution)

---

## 1. Overview

The solution turns the AdventureWorks data warehouse into one associative Qlik Sense app. The app covers sales, salesforce, inventory, finance and operations, using these patterns:

* a three-tier QVD architecture (Extract → Transform → Model)
* a **concatenated link fact** that holds eight business processes in one table
* a **canonical date bridge** (order, ship and due dates on one calendar) and an **as-of calendar** for rolling periods
* parent-child hierarchies, including a **signed GL account roll-up** for the income statement
* a single **expression library** that feeds both script variables and governed master measures
* the whole front end (master items and sheets) **generated as code** through the Qlik Engine API

| Item | Value |
|---|---|
| Source tables | 25 (16 dimensions, 9 facts) |
| Fact rows (source) | ≈ 1.06 million |
| Fact types in model | 8 |
| Master dimensions / measures | 46 / 82 |
| Sheets / objects | 9 / 83 |
| Qlik target | Qlik Sense Desktop or Enterprise (Engine API) |

---

## 2. Source data

* **Origin:** Microsoft `sql-server-samples`, at `samples/databases/adventure-works/data-warehouse-install-script` (MIT licence).
* **Format:** pipe-delimited (`|`), UTF-8, no header row, one file per table.
* **Schema:** taken from the `CREATE TABLE` statements in `Docs/instawdbdw.sql`.
* **Download:** run `python -I Build/00_download_source.py`.

| Fact | Rows | Date range | Grain |
|---|---:|---|---|
| FactInternetSales | 60,398 | 2010-12-29 → 2014-01-28 | order line |
| FactResellerSales | 60,855 | 2010-12-29 → 2013-11-29 | order line |
| FactInternetSalesReason | 64,515 | – | order line × reason |
| FactSalesQuota | 163 | 2010-12 → 2013-09 | employee × quarter |
| FactProductInventory | 776,286 | 2010-12-28 → 2014-06-30 | product × day |
| FactFinance | 39,409 | 2010-12 → 2013-12 | org × dept × scenario × account × month |
| FactCallCenter | 120 | 2014-05 | day × shift |
| FactSurveyResponse | 2,727 | 2012-02 → 2012-04 | customer × sub-category |
| FactCurrencyRate | 14,264 | 2010-12-29 → 2014-02-28 | currency × day |

What profiling showed:

* Sales amounts are in **USD**. Every channel has the same unit prices regardless of `CurrencyKey`.
* `AverageRate` means **USD per one unit** of the currency (GBP ≈ 1.43, JPY ≈ 0.008).
* The finance data has two scenarios: **Actual** and **Budget**. There are no Forecast rows.
* `DimAccount` uses SSAS-style unary operators: `+`, `-` and `~`.
* `DimProduct` and `DimEmployee` are SCD type 2: several surrogate keys exist per natural key, and `Status = 'Current'` marks the latest version.
* 209 products have no sub-category. These are components that are never sold.

---

## 3. Architecture

```
 Data/0_Source  (CSV)
       │  01_Extract.qvs   metadata-driven, typed, FULL / INCREMENTAL
       ▼
 Data/1_Extract  Raw_<Table>.qvd           (1:1 with source, no business logic)
       │  02_Transform.qvs  business rules, conformed dimensions, bridges
       ▼
 Data/2_Transform  DIM_* / FACT_* / BRG_*.qvd
       │  03_Model/*.qvs    optimised loads, link fact, calendars, expression library
       ▼
 AdventureWorks Enterprise Analytics.qvf   (+ master items & sheets from Build/app_spec.py)
```

| App | Script | Reads | Writes |
|---|---|---|---|
| `AW_01_Extract` | Config + SubRoutines + `01_Extract.qvs` | `Data/0_Source/*.csv` | `Data/1_Extract/Raw_*.qvd` |
| `AW_02_Transform` | Config + SubRoutines + `02_Transform.qvs` | `Raw_*.qvd` | `DIM_/FACT_/BRG_*.qvd` |
| `AdventureWorks Enterprise Analytics` | Main + Config + SubRoutines + `03_Model/*` | Transform QVDs | in-memory model |

All three apps use one folder data connection, **`AW_Data`**, which points at the repository root. Every path in the scripts is relative to that connection (see `vPath*` in [§11](#11-configuration-reference)).

There is also an offline path. `Build/01_generate_extract_qvds.py` writes the Tier-1 QVDs with Python (`pyqvd`), using the same file names, field names and data types as `01_Extract.qvs`. This means Tier 2 can be developed without first running the Extract app.

---

## 4. Tier 1 – Extract

**File:** `Scripts/01_Extract.qvs`

* **Metadata driven.** `Config/SourceSchema.txt` lists, for every source column, its table, position, field name, SQL type and a keep flag. The file is generated from the DDL. For each table, the script builds a typed field expression per column, joins them with `Concat()` into one field list, and runs a single generic `LOAD` inside a loop. No field list is hard-coded.
* **Type mapping.**
  * `date` / `datetime` → `Date(Date#(Left(@n,10),'YYYY-MM-DD'))`
  * numeric types → `Num#()`
  * everything else → `Text()`
  * Empty strings become real `NULL`.
* **BLOB columns** (photos and images, type `varbinary`) are dropped.
* **Incremental mode** (`vExtractMode = 'INCREMENTAL'`). For the tables listed in `tmp_IncrementalControl`, the script does the following:
  1. Reads the maximum date from the existing QVD.
  2. Loads source rows on or after that date. It re-reads the last day so late-arriving rows are caught.
  3. Appends the history from the QVD `WHERE NOT Exists(_PK)`, so updated rows replace old versions.
* **Lineage:** each table is logged by `Log.Table`. The log is stored as `_ReloadLog_Extract.qvd`.

---

## 5. Tier 2 – Transform

**File:** `Scripts/02_Transform.qvs`

### 5.1 Mapping tables

| Map | Key → value | Used for |
|---|---|---|
| `Map_FX_Daily` | `CurrencyKey|DateKey` → AverageRate | sales in transaction currency |
| `Map_FX_Monthly` | `CurrencyKey|YYYYMM` → avg rate | finance local → USD |
| `Map_Geo_*` | GeographyKey → city / state / country / postcode | denormalise geography into Customer and Reseller (avoids a geography loop) |
| `Map_Subcat_*`, `Map_Category_Name` | product snowflake | flatten Product |
| `Map_Product_Current*` | ProductAlternateKey → current list price / cost | SCD-2 "current" attributes |
| `Map_Org_Currency`, `Map_Org_EffOwnership` | organisation | finance currency and consolidation |
| `Map_PnL_Order` | account → presentation order | curated income statement |
| `Map_Reason_*` | sales reason | reason bridge |

### 5.2 Dimensions

| QVD | Key | Highlights |
|---|---|---|
| `DIM_Product` | %ProductKey | category and sub-category flattened; decoded line / class / style; current vs historical version; **one placeholder member per sub-category** (key `100000 + SubcategoryKey`) so survey facts share the product dimension |
| `DIM_Customer` | %CustomerKey | demographics; age and age band at the data anchor; **income band via `IntervalMatch`**; **RFM scoring** (see 5.4); PII such as e-mail, phone and address excluded |
| `DIM_Reseller` | %ResellerKey | business type, size band, order frequency, geography |
| `DIM_Employee` | %EmployeeKey | `Hierarchy()` → `Org Level 1..n`, `Reports To`, `Reporting Line`, `Org Depth`; PII excluded |
| `DIM_Organization` | %OrganizationKey | `Hierarchy()` → `Entity Level 1..n`; **effective ownership %** |
| `DIM_Account` | %AccountKey | `Hierarchy()` → `Account Level 1..n`, type, operator |
| `DIM_DepartmentGroup` | %DepartmentGroupKey | parent-child |
| `DIM_SalesTerritory`, `DIM_Promotion`, `DIM_Currency`, `DIM_Scenario` | – | reference dimensions |

### 5.3 Bridges

| QVD | Purpose |
|---|---|
| `BRG_AccountRollup` | Maps every account to itself and all of its ancestors, built with `HierarchyBelongsTo()`. `[Rollup Sign]` is computed from the operator path (see 5.5). It also carries `[P&L Line]` (any account) and `[P&L Statement Line]` (the curated lines). |
| `BRG_EmployeeRollup` | Maps each employee to every manager above them. Selecting `[Manager (Team Roll-up)]` selects the whole team. |
| `BRG_SalesReason` | Many-to-many link from an internet order line to its sales reasons. |

### 5.4 Facts

| QVD | FactType | Notable derived fields |
|---|---|---|
| `FACT_InternetSales` | Internet Sales | Gross Profit, Sales Amount (Txn Currency), Days To Ship, Late Shipment Flag, order enrichment |
| `FACT_ResellerSales` | Reseller Sales | same as Internet Sales, with %ResellerKey and %EmployeeKey |
| `FACT_SalesQuota` | Sales Quota | – |
| `FACT_Inventory` | Inventory | **daily rows → month-end snapshot.** Units In/Out are summed; Units On Hand and Unit Cost come from `FirstSortedValue(..., -MovementDate)`. Inventory Value is semi-additive. |
| `FACT_Finance` | Finance | Finance Amount (Local), Finance Amount (USD), Finance Amount (Consolidated) |
| `FACT_CallCenter` | Call Center | shift as a dual so it sorts correctly |
| `FACT_Survey` | Survey | %ProductKey points to the sub-category placeholder |
| `FACT_FXRate` | FX Rate | average and end-of-day rate |

Every fact has a `%FactKey` (for example `'IS|' & RecNo()`) and a `_TxnDate` field. The model tier uses both.

**Order enrichment (`SUB Transform.EnrichOrders`)** runs for both sales channels:

1. Aggregate to order level (order number, entity, date, order value).
2. Sort by entity and date, then number the orders with `Previous()` / `Peek()`. The result is `[Order Sequence]` and `[New vs Returning]`.
3. Find each entity's first order, which gives `[Cohort Month]`, `[Cohort Year]` and `[Months Since First Order]`.
4. Use `IntervalMatch` to put each order total into an `[Order Value Band]`.
5. `LEFT JOIN` the results back onto the order-line fact.

**RFM scoring:**

* **R (recency)** = days since the last order. It is scored into quintiles with thresholds from `Fractile()` at 0.2, 0.4, 0.6 and 0.8.
* **M (monetary)** = lifetime sales, scored the same way.
* **F (frequency)** uses fixed business thresholds (1, 2, 3, 4–5, 6+), because the order counts are too clustered for quintiles to work.
* The scores are combined into 8 named segments: Champions, Loyal Customers, New Customers, Potential Loyalists, At Risk, Lost, Hibernating and Need Attention. Each segment is stored as a dual so it sorts in a fixed order.

### 5.5 Signed GL roll-up

The chart of accounts uses SSAS unary operators. Each account's operator says how it rolls into its parent: `+` adds, `-` subtracts, and `~` is ignored. The roll-up is built in four steps:

1. `Hierarchy()` builds `_AccOpPath`, the string of operators on the path from the root down to each account.
2. `HierarchyBelongsTo()` produces one row for each (account, ancestor) pair, together with `DepthDiff`.
3. The operators that matter for a pair are the last `DepthDiff` characters of the account's path. The sign is then:

   ```
   Rollup Sign = 0   if that substring contains '~'
              = -1  if it contains an odd number of '-'
              = +1  otherwise
   ```

4. The value of **any** P&L line is `Sum([Finance Amount] * [Rollup Sign])` with `[P&L Line] = <line>`. No line formulas are hard-coded. Gross Margin, Operating Profit and Net Income all come from the account hierarchy.

### 5.6 Consolidation

Each entity's effective ownership is the product of the ownership percentages along its path from the root. The script splits the path with `SubField()` and computes the product as `Exp(Sum(Log(part)))`. `[Finance Amount (Consolidated)]` is then the USD amount multiplied by the effective ownership.

---

## 6. Tier 3 – Data model

**Files:** `Scripts/03_Model/10_Main.qvs` … `90_Exit.qvs`

```
 DIM_Product  DIM_Customer  DIM_Reseller  DIM_Employee ── BRG_EmployeeRollup
        \          |             |           /
 DIM_Promotion ── [ Fact ] ──────────────── DIM_Organization
 DIM_Currency ───/  │  │  \                 DIM_DepartmentGroup
 DIM_SalesTerritory │  │   BRG_SalesReason  DIM_Scenario
                    │  │                    DIM_Account ── BRG_AccountRollup
                DateBridge
                    │
              MasterCalendar ── AsOfCalendar          _ReloadLog (data island)
```

### 6.1 Why a concatenated fact

The facts share many dimensions but at different grains. For example, quota is per employee and quarter, inventory per product and month, and surveys per sub-category. A link table would need a composite key for every combination of grains and would grow with each new fact. Concatenating the facts instead gives:

* one association path, with no synthetic keys and no loops
* the best calculation-engine performance
* `FactType` as the discriminator in set analysis (`$(vSetSales)`, `$(vSetInv)`, …)

Fields that a fact type doesn't have are simply `NULL` on its rows.

### 6.2 Load sequence

1. **Link Fact.** `LOAD * FROM FACT_*.qvd` for all eight facts, using `Concatenate`. These are optimised QVD loads.
2. **Data anchor.** The anchor is the month-end of the latest month in which *both* sales channels have data (2013-11-30). Internet sales run two months longer than reseller sales, so anchoring on the shared month keeps YTD and R12 comparisons fair.
3. **DateBridge.** One row per fact row and date role. `_TxnDate` is then dropped from `Fact`.
4. **Dimensions and bridges.** Optimised QVD loads in a loop.
5. **`AUTONUMBER %FactKey, %SalesLineKey`.** Converts the string keys to integers.
6. **MasterCalendar and AsOfCalendar.**
7. **Expression library.**
8. **Section Access** (only if enabled).
9. **Governance.** The model log is merged with the Extract and Transform logs, field comments and tags are applied from `DataDictionary.txt`, and table comments are added.

### 6.3 Key fields

| Key | Tables |
|---|---|
| %FactKey | Fact, DateBridge |
| %DateKey | DateBridge, MasterCalendar |
| MonthSeq | MasterCalendar, AsOfCalendar |
| %ProductKey | Fact, DIM_Product |
| %CustomerKey | Fact, DIM_Customer |
| %ResellerKey | Fact, DIM_Reseller |
| %EmployeeKey | Fact, DIM_Employee, BRG_EmployeeRollup |
| %PromotionKey / %CurrencyKey / %SalesTerritoryKey | Fact, matching dimension |
| %OrganizationKey / %DepartmentGroupKey / %ScenarioKey | Fact, matching dimension |
| %AccountKey | Fact, DIM_Account, BRG_AccountRollup |
| %SalesLineKey | Fact, BRG_SalesReason |

Every other field name is unique across the model, so no table pair shares a non-key field.

---

## 7. Calendars

### 7.1 Canonical date (`DateBridge`)

| DateType | Present for | Date used |
|---|---|---|
| Transaction | every fact type | order / snapshot / posting / rate date |
| Ship | Internet and Reseller sales | ship date |
| Due | Internet and Reseller sales | due date |

Every measure fixes the date role. Most use `$(vSetTxn)`. The fulfilment measures use `$(vSetShip)` or `$(vSetDue)` (for example *Sales (by Ship Date)*).

### 7.2 MasterCalendar

The calendar is generated over the full date range using the `FieldValue()` technique, which reads the field's distinct values instead of scanning the fact table. It contains:

* **Gregorian fields:** Date, Year, Quarter, Month, Year-Quarter, Year-Month, Week, Year-Week, Weekday, Day, Day Type, and `MonthSeq = Year*12 + Month - 1`.
* **Fiscal fields** (the year starts in July and is named by the calendar year in which it ends): Fiscal Year, Fiscal Quarter, Fiscal Year-Quarter, Fiscal Month No.
* **Relative-period flags**, which are hidden and anchored on `vAnchorDate`: `%CYTD`, `%PYTD`, `%FYTD`, `%PFYTD`, `%R12`, `%PR12`, `%UpToAnchor`, and `Months Ago`.

### 7.3 AsOfCalendar

Every month is linked to itself and the 23 months before it, through `MonthSeq`. The table has two fields:

* `[As-Of Month]` – the month in which the rolling window ends.
* `[As-Of Months Ago]` – how many months back each linked month is, from 0 to 23.

Rolling-12 is `[As-Of Months Ago]={"<12"}` and the prior rolling-12 is `{">=12<24"}`.

---

## 8. Expression library and master items

**File:** `Scripts/Config/ExpressionLibrary.txt`. It is pipe-delimited with the columns `Name|Type|Group|Label|Format|Expression|Description`.

| Type | Count | Becomes |
|---|---:|---|
| `set` | 23 | variables `vSet*`, `vClearTime` (set-analysis modifiers) |
| `color` | 5 | variables `vColor*` |
| `measure` | 82 | variables `vE_*` **and** master measures `m_vE_*` (defined as `$(vE_*)`) |

* **Why the values aren't expanded at reload:** the script assigns each variable with `LET $(name) = Peek('Expression', …)`. Peek returns plain text, so any `$(…)` inside a definition stays literal and is only expanded when a chart calculates.
* **Where formulas live:** every master measure references its variable instead of copying the formula. Changing a KPI therefore means editing one line of this file.
* **Selection-aware prior year:** `vSetPYSel = MonthSeq={">=$(=Min(MonthSeq)-12)<=$(=Max(MonthSeq)-12)"}`.
* **Semi-additive inventory:** `vSetLatestInvMonth` restricts a measure to the latest inventory snapshot in the current selection. The `(Month-End)` variants of the inventory measures are for use with a month dimension.
* **Finance measures:** `GL Actual` and `GL Budget` must be used with `[P&L Line]` or `[P&L Statement Line]` as a dimension. Named lines such as *Net Income (GL)* already fix the line inside the measure.

Master dimensions come from `Build/app_spec.py`:

* single-field dimensions;
* drill-downs for Calendar, Fiscal, Territory and Product;
* generated drill-downs for the Management, Legal Entity and Chart of Accounts hierarchies. These are built from the `Org Level n`, `Entity Level n` and `Account Level n` fields that exist after reload.

---

## 9. Sheets

| # | Sheet | Main content |
|---|---|---|
| 1 | Executive Overview | 6 KPIs vs prior year / budget; monthly sales vs LY with GM % (combo); channel mix; territory treemap; category × channel; top-10 products |
| 2 | Sales Performance | filters; rolling-12 vs prior rolling-12 (as-of); region sales with YoY; territory × year pivot; order-value bands |
| 3 | Product & Profitability | sub-category scatter (sales vs GM %, size = units); category › sub-category › product treemap; product table with colour-coded margin |
| 4 | Customer Analytics | RFM segments; income × age band; **cohort retention pivot** with heat-map background; purchase reasons (many-to-many) |
| 5 | Reseller & Salesforce | sales vs quota by fiscal quarter; attainment gauge; rep scorecard with RAG colouring; manager team roll-up; reseller segments |
| 6 | Inventory Health | closing value, units, days of supply, stock turns, SKUs below reorder point; month-end trend with flows; stock status table |
| 7 | Finance – P&L | **income-statement waterfall**; P&L pivot actual vs budget by fiscal year with variance colouring; opex by department; net income actual / budget / consolidated |
| 8 | Operations & Fulfilment | lead time and late %; the same sales shown by order, ship and due date; call centre by shift and day; FX trends; survey responses |
| 9 | Data Model & Lineage | reload log for all tiers; fact composition; date coverage by fact type and date role |

The sheets use a 24 × 12 grid. Each object has a fixed, readable ID (for example `exec-trend` or `fin-waterfall`), so rebuilds produce the same object IDs every time.

---

## 10. Build and deployment

### 10.1 Prerequisites

* Python 3.11+ with the packages in `requirements.txt`
* **Qlik Sense Desktop**, running and signed in (its engine listens on `ws://localhost:4848`), or a Qlik Sense Enterprise engine you can reach with valid authentication

### 10.2 Steps

```powershell
pip install -r requirements.txt
python -I Build/00_download_source.py          # 1. source CSVs + DDL
python -I Build/01_generate_extract_qvds.py    # 2. SourceSchema.txt + Tier-1 QVDs (offline)
python -I Build/02_build_qlik_apps.py          # 3. apps, reloads, master items, sheets, validation
```

`02_build_qlik_apps.py` does the following for each app:

1. Deletes any previous build.
2. Creates the app.
3. Creates or updates the `AW_Data` folder connection.
4. Composes the script from the `.qvs` files and saves a copy in `Scripts/_Composed/`.
5. Reloads the app. If the reload fails, it prints the tail of the script log.

For the model app it then does the following:

1. Reads the field list and the tables-and-keys structure, and checks for synthetic keys.
2. Creates the master dimensions and measures, then the sheets and their objects.
3. Checks every object's layout for `qError`.
4. **Reconciles** model totals against the raw QVDs: sales, quota, row counts per fact type, units issued, and sales through the date bridge.
5. Takes a snapshot of every KPI with no selections.
6. Writes `Docs/Build_Report.md`, saves the app, and copies the `.qvf` into `App/`.

Options:

| Flag | Effect |
|---|---|
| `--skip-extract` | reuse the existing `Raw_*.qvd` files (for example the Python-generated ones) |
| `--url` | engine URL (default `ws://localhost:4848/app/engineData`) |
| `--header` | extra HTTP header (repeatable), for Enterprise header authentication |

### 10.3 Manual build (no Python)

1. In Qlik Sense, create a folder connection named **AW_Data** that points to the repository root.
2. Create three apps. Paste `Scripts/_Composed/<app>.qvs` into each one and reload them in this order: Extract → Transform → Model.
3. The sheets and master items are only created by the builder. A manual build gives you the data model and the variables.

---

## 11. Configuration reference

All configuration is in `Scripts/Config/00_Config.qvs`.

| Variable | Default | Meaning |
|---|---|---|
| `vConnection` | `lib://AW_Data` | folder connection |
| `vPathSource` / `vPathExtract` / `vPathTransform` / `vPathConfig` | sub-folders of the connection | tier paths |
| `vFiscalYearStartMonth` | 7 | first month of the fiscal year |
| `vReportingCurrency` | USD | reporting currency (informational) |
| `vExtractMode` | FULL | FULL or INCREMENTAL |
| `vEnableSectionAccess` | 0 | 1 turns on row-level security |
| `HidePrefix` | `%` | hides key and flag fields from users |

Metadata files:

| File | Purpose |
|---|---|
| `SourceSchema.txt` | drives the generic extract; regenerate with `Build/01_generate_extract_qvds.py --schema-only` |
| `ExpressionLibrary.txt` | every variable and KPI |
| `DataDictionary.txt` | field comments and tags shown in the data model viewer |

---

## 12. Conventions

| Item | Convention |
|---|---|
| Key fields | `%Name` (hidden) |
| Temporary tables | `tmp_*`, dropped in the same tab |
| Mapping tables | `Map_<Entity>_<Attribute>` |
| QVDs | `Raw_`, `DIM_`, `FACT_`, `BRG_` |
| User-facing fields | business names with spaces, e.g. `[Sales Amount]` |
| Subroutines | namespaced: `Log.*`, `Qvd.*`, `Util.*`, `Transform.*` |
| Variables | `vSet*` set modifiers, `vE_*` expressions, `vColor*` colours, `vPath*` paths |
| Script tabs | each `.qvs` file starts with `///$tab <Name>` |
| Duals | used for every banded or ordered attribute so it sorts correctly |

---

## 13. Security

`Scripts/03_Model/60_SectionAccess.qvs` is controlled by `vEnableSectionAccess`.

* **Reduction field:** `TERRITORY_GROUP`, an upper-case copy of `[Territory Group]` added to `DIM_SalesTerritory`.
* **Before enabling:** replace the sample `USERID` values with real directory accounts. Always keep an `ADMIN` row for the reload service account.
* **Strict reduction:** facts that have no territory (Finance, Inventory, Call Center, FX) are visible only to users whose `TERRITORY_GROUP` is `*`.
* **PII:** personal data is left out in the transform tier. That covers customer e-mail, phone and address, and employee national ID, contact details and pay.

---

## 14. Assumptions and known limitations

* **Finance currency.** `FactFinance.Amount` is assumed to be in the organisation's local currency, which is the AdventureWorks SSAS convention. It is converted to USD at the monthly average rate. If the amounts are actually already in USD, set the FX factor in `FACT_Finance` to 1.
* **Not reloaded yet.** The Qlik scripts and sheet definitions have only passed a static check (brackets, quotes, the order in which mapping tables are defined and used). They have **not yet been reloaded in a Qlik engine**. Run the builder and review `Docs/Build_Report.md` before relying on the numbers.
* **Short fact periods.** Call-centre data covers May 2014 only, and survey data covers February–April 2012 only.
* **YTD / R12 anchor.** These KPIs stop at the data anchor (2013-11-30). Internet sales after that date appear in trends but not in YTD or R12 KPIs.
* **Generic finance measures.** `GL Actual` and `GL Budget` give misleading totals unless they are split by `[P&L Line]` or `[P&L Statement Line]`.
* **Inventory with other dimensions.** The `(Month-End)` inventory measures add up across months if they are used with a quarter or year dimension. Use the closing variants for periods longer than a month.

---

## 15. Extending the solution

* **Add a source table:** add its rows to `SourceSchema.txt`, or re-run the schema export after updating the DDL. The extract loop picks it up with no script change.
* **Add a fact:**
  1. Build `FACT_<Name>` in Transform, with `%FactKey`, `FactType` and `_TxnDate`.
  2. Add it to the `FOR EACH` list in `20_Fact.qvs`.
  3. Add a `vSet<Name>` row to the expression library.
* **Add a KPI:** add a `measure` row to `ExpressionLibrary.txt` and rebuild. The variable and the master measure are both created from that row.
* **Add a sheet or chart:** add a block to `sheets()` in `Build/app_spec.py`, using the helpers `kpi`, `bar`, `combo`, `line`, `pie`, `treemap`, `scatter`, `table`, `pivot`, `waterfall`, `gauge` and `filterpane`.
