"""
Build the three-tier AdventureWorks Qlik Sense solution through the Engine API
=============================================================================
  AW_01_Extract                    CSV  -> Data/1_Extract/Raw_*.qvd
  AW_02_Transform                  Raw  -> Data/2_Transform/DIM_/FACT_/BRG_*.qvd
  AdventureWorks Enterprise Analytics  model + master items + 9 sheets  (.qvf)

For every app:  (re)create -> folder connection -> composed script -> reload
                -> (model only) master items, sheets, validation -> save.
The finished .qvf files are copied to  App/  and a build report is written
to Docs/Build_Report.md (data model, synthetic-key check, KPI reconciliation
against the raw source, visual calculation errors).

Prerequisite: Qlik Sense Desktop running and signed in  (engine on :4848).

Usage
  python -I Build/02_build_qlik_apps.py                       # all tiers
  python -I Build/02_build_qlik_apps.py --skip-extract        # reuse Raw QVDs
  python -I Build/02_build_qlik_apps.py --url wss://server/app/ --header "X-Qlik-User: ..."
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import app_spec  # noqa: E402
from qlik_engine import Engine, EngineError, Handle  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "Scripts"
COMPOSED = SCRIPTS / "_Composed"
APP_OUT = ROOT / "App"
DOCS = ROOT / "Docs"

MODEL_APP = "AdventureWorks Enterprise Analytics"
TIERS = [
    ("AW_01_Extract", [SCRIPTS / "01_Extract.qvs"]),
    ("AW_02_Transform", [SCRIPTS / "02_Transform.qvs"]),
    (MODEL_APP, sorted((SCRIPTS / "03_Model").glob("*.qvs"))),
]
APP_DESCRIPTION = (
    "AdventureWorks enterprise analytics on a 3-tier QVD architecture. "
    "Concatenated link fact (8 business processes), canonical date bridge, as-of calendar, "
    "signed GL roll-up bridge, management & legal-entity hierarchies, RFM / cohort analytics, "
    "governed expression library. Source: Microsoft AdventureWorksDW sample (MIT).")


# --------------------------------------------------------------------------------------
def compose_script(app_name: str, files: list[Path]) -> str:
    cfg = (SCRIPTS / "Config" / "00_Config.qvs").read_text(encoding="utf-8")
    lib = (SCRIPTS / "Lib" / "SubRoutines.qvs").read_text(encoding="utf-8")
    body = [f.read_text(encoding="utf-8") for f in files]
    if app_name == MODEL_APP:      # Main (read-me) tab first
        parts = [body[0], cfg, lib, *body[1:]]
    else:
        parts = [cfg, lib, *body]
    text = "\n\n".join(p.strip("﻿\n") for p in parts) + "\n"
    COMPOSED.mkdir(exist_ok=True)
    (COMPOSED / f"{app_name}.qvs").write_text(text, encoding="utf-8")
    return text


def open_fresh_app(eng: Engine, name: str) -> tuple[Handle, str]:
    docs = eng.global_.call("GetDocList")["qDocList"]
    for d in docs:
        if d.get("qDocName") in (name, f"{name}.qvf") or d.get("qTitle") == name:
            print(f"  - deleting previous build {d['qDocId']}")
            eng.global_.call("DeleteApp", qAppId=d["qDocId"])
    app_id = eng.global_.call("CreateApp", qAppName=name)["qAppId"]
    try:
        res = eng.global_.call("OpenDoc", qDocName=app_id)
    except EngineError as e:
        if "already open" not in str(e).lower():
            raise
        res = eng.global_.call("GetActiveDoc")
    return eng.global_.child(res), app_id


def ensure_connection(app: Handle) -> None:
    conns = app.call("GetConnections")["qConnections"]
    spec = {"qName": "AW_Data", "qConnectionString": str(ROOT), "qType": "folder"}
    existing = [c for c in conns if c["qName"] == "AW_Data"]
    if existing:
        app.call("ModifyConnection", qConnectionId=existing[0]["qId"], qConnection=spec, qOverrideCredentials=False)
    else:
        app.call("CreateConnection", qConnection=spec)


def reload(app: Handle, name: str) -> None:
    t0 = time.perf_counter()
    res = app.call("DoReloadEx", qParams={"qMode": 0, "qPartial": False, "qDebug": False})["qResult"]
    secs = time.perf_counter() - t0
    log = res.get("qScriptLogFile", "")
    if not res.get("qSuccess"):
        print(f"  !! reload FAILED ({secs:.1f}s) - script log: {log}")
        try:
            lines = Path(log).read_text(encoding="utf-8", errors="replace").splitlines()
            print("\n".join(lines[-60:]))
        except OSError:
            pass
        raise SystemExit(2)
    print(f"  - reload OK in {secs:.1f}s  (log: {log})")


# --------------------------------------------------------------------------------------
def model_fields(app: Handle) -> set[str]:
    obj = app.child(app.call("CreateSessionObject", qProp={
        "qInfo": {"qType": "FieldList"},
        "qFieldListDef": {"qShowSystem": False, "qShowHidden": True, "qShowSemantic": True}}))
    items = obj.call("GetLayout")["qLayout"]["qFieldList"]["qItems"]
    return {i["qName"] for i in items}


def data_model_report(app: Handle) -> tuple[list[dict], list[str]]:
    res = app.call("GetTablesAndKeys", qWindowSize={"qcx": 1000, "qcy": 1000}, qNullSize={"qcx": 0, "qcy": 0},
                   qCellHeight=30, qSyntheticMode=False, qIncludeSysVars=False)
    tables = []
    for t in res["qtr"]:
        keys = [f["qName"] for f in t["qFields"] if f.get("qKeyType") not in (None, "NOT_KEY")]
        tables.append({"table": t["qName"], "rows": t["qNoOfRows"], "fields": len(t["qFields"]),
                       "keys": keys, "synthetic": t.get("qIsSynthetic", False) or t["qName"].startswith("$Syn")})
    problems = [t["table"] for t in tables if t["synthetic"]]
    return tables, problems


def build_master_items(app: Handle, fields: set[str]) -> tuple[int, int]:
    dims = app_spec.master_dimensions(fields)
    for d in dims:
        missing = [f for f in d["qDim"]["qFieldDefs"] if f not in fields]
        if missing:
            print(f"  !! master dimension {d['qInfo']['qId']} skipped - unknown field(s) {missing}")
            continue
        app.call("CreateDimension", qProp=d)
    meas = app_spec.master_measures()
    for m in meas:
        app.call("CreateMeasure", qProp=m)
    return len(dims), len(meas)


def build_sheets(app: Handle) -> list[str]:
    created = []
    for s in app_spec.sheets():
        cells = []
        for obj, col, row, cs, rs in s["cells"]:
            props = obj[0] if isinstance(obj, tuple) else obj
            cells.append({"name": props["qInfo"]["qId"], "type": props["visualization"],
                          "col": col, "row": row, "colspan": cs, "rowspan": rs,
                          "bounds": {"x": col / app_spec.GRID_COLS * 100, "y": row / app_spec.GRID_ROWS * 100,
                                     "width": cs / app_spec.GRID_COLS * 100,
                                     "height": rs / app_spec.GRID_ROWS * 100}})
        sheet_props = {
            "qInfo": {"qId": s["id"], "qType": "sheet"},
            "qMetaDef": {"title": s["title"], "description": s["desc"]},
            "rank": s["rank"], "columns": app_spec.GRID_COLS, "rows": app_spec.GRID_ROWS,
            "cells": cells, "thumbnail": {"qStaticContentUrlDef": {}},
            "qChildListDef": {"qData": {"title": "/title"}},
        }
        sheet = app.child(app.call("CreateObject", qProp=sheet_props))
        for obj, *_ in s["cells"]:
            if isinstance(obj, tuple):
                pane_props, children = obj
                pane = sheet.child(sheet.call("CreateChild", qProp=pane_props))
                for c in children:
                    pane.call("CreateChild", qProp=c)
                created.append(pane_props["qInfo"]["qId"])
            else:
                sheet.call("CreateChild", qProp=obj)
                created.append(obj["qInfo"]["qId"])
        print(f"  - sheet '{s['title']}': {len(s['cells'])} objects")
    return created


def _find_errors(node, path="") -> list[str]:
    errs = []
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "qError" and v:
                errs.append(f"{path}: {v}")
            else:
                errs += _find_errors(v, f"{path}/{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            errs += _find_errors(v, f"{path}[{i}]")
    return errs


def validate_objects(app: Handle, ids: list[str]) -> dict[str, list[str]]:
    bad = {}
    for oid in ids:
        try:
            obj = app.child(app.call("GetObject", qId=oid))
            layout = obj.call("GetLayout")["qLayout"]
            errs = _find_errors(layout)
            if errs:
                bad[oid] = errs[:3]
        except EngineError as e:
            bad[oid] = [str(e)]
    return bad


def evaluate(app: Handle, expr: str):
    v = app.call("EvaluateEx", qExpression=expr)["qValue"]
    return v.get("qNumber") if v.get("qIsNumeric") else v.get("qText")


def reconcile(app: Handle) -> list[tuple[str, float, object, bool]]:
    """Model figures vs truth computed independently from the raw extract QVDs."""
    import pandas as pd
    from pyqvd import QvdTable

    def raw(t):
        return QvdTable.from_qvd(str(ROOT / "Data" / "1_Extract" / f"Raw_{t}.qvd")).to_pandas()

    inv = raw("FactProductInventory")
    inv_months = inv.assign(m=pd.to_datetime(inv["MovementDate"]).dt.to_period("M")).groupby(
        ["ProductKey", "m"]).ngroups
    truth = [
        ("Internet sales (USD)", "Sum({<FactType={'Internet Sales'}>} [Sales Amount])",
         raw("FactInternetSales")["SalesAmount"].sum()),
        ("Reseller sales (USD)", "Sum({<FactType={'Reseller Sales'}>} [Sales Amount])",
         raw("FactResellerSales")["SalesAmount"].sum()),
        ("Sales quota (USD)", "Sum({<FactType={'Sales Quota'}>} [Sales Quota Amount])",
         raw("FactSalesQuota")["SalesAmountQuota"].sum()),
        ("Internet order lines", "Count({<FactType={'Internet Sales'}>} FactType)", len(raw("FactInternetSales"))),
        ("Reseller order lines", "Count({<FactType={'Reseller Sales'}>} FactType)", len(raw("FactResellerSales"))),
        ("Finance postings", "Count({<FactType={'Finance'}>} FactType)", len(raw("FactFinance"))),
        ("Inventory month-end snapshots", "Count({<FactType={'Inventory'}>} FactType)", inv_months),
        ("FX rate rows", "Count({<FactType={'FX Rate'}>} FactType)", len(raw("FactCurrencyRate"))),
        ("Call-centre rows", "Count({<FactType={'Call Center'}>} FactType)", len(raw("FactCallCenter"))),
        ("Survey responses", "Sum({<FactType={'Survey'}>} [Survey Responses])", len(raw("FactSurveyResponse"))),
        ("Units issued (inventory)", "Sum({<FactType={'Inventory'}>} [Units Out])", inv["UnitsOut"].sum()),
        ("Internet sales via date bridge (Transaction)", "$(vE_SalesIS)",
         raw("FactInternetSales")["SalesAmount"].sum()),
    ]
    out = []
    for label, expr, expected in truth:
        got = evaluate(app, expr)
        ok = isinstance(got, (int, float)) and abs(got - float(expected)) <= max(0.01, abs(expected) * 1e-9)
        out.append((label, float(expected), got, ok))
    return out


def kpi_snapshot(app: Handle) -> list[tuple[str, object]]:
    rows = []
    for r in app_spec.load_expression_library():
        if r["Type"] == "measure":
            try:
                rows.append((r["Label"], evaluate(app, f"$({r['Name']})")))
            except EngineError as e:
                rows.append((r["Label"], f"ERROR {e}"))
    return rows


# --------------------------------------------------------------------------------------
def write_report(tables, problems, recon, kpis, obj_errors, counts) -> Path:
    DOCS.mkdir(exist_ok=True)
    L = [f"# Build report - {MODEL_APP}", "", f"Built: {datetime.now():%Y-%m-%d %H:%M}", "",
         f"Master dimensions: {counts[0]} | master measures: {counts[1]} | sheet objects: {counts[2]}", "",
         "## Data model", "", "| Table | Rows | Fields | Key fields |", "|---|---:|---:|---|"]
    for t in sorted(tables, key=lambda x: (-x["rows"])):
        L.append(f"| {t['table']} | {t['rows']:,} | {t['fields']} | {', '.join(t['keys'])} |")
    L += ["", f"**Synthetic keys / tables:** {'NONE' if not problems else ', '.join(problems)}", "",
          "## Reconciliation vs raw source", "", "| Check | Source | Model | OK |", "|---|---:|---:|:-:|"]
    for label, exp, got, ok in recon:
        g = f"{got:,.2f}" if isinstance(got, (int, float)) else str(got)
        L.append(f"| {label} | {exp:,.2f} | {g} | {'PASS' if ok else 'FAIL'} |")
    L += ["", "## KPI snapshot (no selections)", "", "| KPI | Value |", "|---|---:|"]
    for label, v in kpis:
        L.append(f"| {label} | {v:,.4f} |" if isinstance(v, (int, float)) else f"| {label} | {v} |")
    L += ["", "## Visual calculation errors", ""]
    L += ([f"- `{k}`: {'; '.join(v)}" for k, v in obj_errors.items()] or ["None - every object calculated."])
    path = DOCS / "Build_Report.md"
    path.write_text("\n".join(L) + "\n", encoding="utf-8")
    return path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="ws://localhost:4848/app/engineData")
    ap.add_argument("--header", action="append", default=[])
    ap.add_argument("--skip-extract", action="store_true", help="reuse existing Raw_*.qvd")
    args = ap.parse_args()

    APP_OUT.mkdir(exist_ok=True)
    for name, files in TIERS:
        if args.skip_extract and name == "AW_01_Extract":
            continue
        print(f"\n=== {name} ===")
        script = compose_script(name, files)
        eng = Engine(args.url, args.header)
        try:
            app, app_id = open_fresh_app(eng, name)
            ensure_connection(app)
            app.call("SetScript", qScript=script)
            app.call("DoSave")
            reload(app, name)

            if name == MODEL_APP:
                fields = model_fields(app)
                tables, problems = data_model_report(app)
                print(f"  - data model: {len(tables)} tables, synthetic: {problems or 'none'}")
                nd, nm = build_master_items(app, fields)
                print(f"  - master items: {nd} dimensions, {nm} measures")
                ids = build_sheets(app)
                props = app.call("GetAppProperties")["qProp"]
                props["description"] = APP_DESCRIPTION
                app.call("SetAppProperties", qProp=props)
                obj_errors = validate_objects(app, ids)
                recon = reconcile(app)
                kpis = kpi_snapshot(app)
                rpt = write_report(tables, problems, recon, kpis, obj_errors, (nd, nm, len(ids)))
                print(f"  - reconciliation: {sum(r[3] for r in recon)}/{len(recon)} checks passed")
                print(f"  - objects with calc errors: {len(obj_errors)}")
                print(f"  - report: {rpt}")
            app.call("DoSave")
        finally:
            eng.close()

        src = Path(app_id)
        if src.exists():
            shutil.copy2(src, APP_OUT / src.name)
            print(f"  - saved {APP_OUT / src.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
