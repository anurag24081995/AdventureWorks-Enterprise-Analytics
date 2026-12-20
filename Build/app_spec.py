"""
Declarative specification of the AdventureWorks Enterprise Analytics front end:
master dimensions, master measures (generated from the expression library),
and 9 sheets of native Qlik Sense visualisations.

Everything here is plain property JSON for the Qlik Engine API, produced by
small helper functions so the sheet layouts stay readable.
"""
from __future__ import annotations

import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPR_LIB = ROOT / "Scripts" / "Config" / "ExpressionLibrary.txt"

C_PRIMARY = "#1F4E79"
C_SECOND = "#9DB4CC"
C_GOOD = "#2E7D32"
C_BAD = "#C62828"
C_WARN = "#EF8F00"
C_ACCENT = "#00838F"

GRID_COLS, GRID_ROWS = 24, 12

# --------------------------------------------------------------------------------------
# Number formats
# --------------------------------------------------------------------------------------
FORMATS = {
    "money":  {"qType": "M", "qnDec": 0, "qUseThou": 1, "qFmt": "$#,##0;-$#,##0", "qDec": ".", "qThou": ","},
    "money2": {"qType": "M", "qnDec": 2, "qUseThou": 1, "qFmt": "$#,##0.00;-$#,##0.00", "qDec": ".", "qThou": ","},
    "pct":    {"qType": "F", "qnDec": 1, "qUseThou": 0, "qFmt": "0.0%", "qDec": ".", "qThou": ","},
    "int":    {"qType": "F", "qnDec": 0, "qUseThou": 1, "qFmt": "#,##0", "qDec": ".", "qThou": ","},
    "num1":   {"qType": "F", "qnDec": 1, "qUseThou": 1, "qFmt": "#,##0.0", "qDec": ".", "qThou": ","},
    "num2":   {"qType": "F", "qnDec": 2, "qUseThou": 1, "qFmt": "#,##0.00", "qDec": ".", "qThou": ","},
    "rate":   {"qType": "F", "qnDec": 4, "qUseThou": 0, "qFmt": "0.0000", "qDec": ".", "qThou": ","},
    "date":   {"qType": "D", "qnDec": 0, "qUseThou": 0, "qFmt": "YYYY-MM-DD", "qDec": ".", "qThou": ","},
}


# --------------------------------------------------------------------------------------
# Expression library -> master measures
# --------------------------------------------------------------------------------------
def load_expression_library() -> list[dict]:
    with EXPR_LIB.open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh, delimiter="|", quoting=csv.QUOTE_NONE))


def master_measures() -> list[dict]:
    out = []
    for row in load_expression_library():
        if row["Type"] != "measure":
            continue
        out.append({
            "qInfo": {"qId": f"m_{row['Name']}", "qType": "measure"},
            "qMeasure": {
                "qLabel": row["Label"],
                "qDef": f"$({row['Name']})",
                "qGrouping": "N",
                "qExpressions": [],
                "qActiveExpression": 0,
                "qNumFormat": FORMATS[row["Format"]],
                "isCustomFormatted": True,
                "numFormatFromTemplate": False,
            },
            "qMetaDef": {"title": row["Label"],
                         "description": f"{row['Description']}\n\nDefinition: {row['Expression']}\n"
                                        f"Source: ExpressionLibrary.txt -> variable {row['Name']}",
                         "tags": [row["Group"], "Governed KPI"]},
        })
    return out


# --------------------------------------------------------------------------------------
# Master dimensions
# --------------------------------------------------------------------------------------
def _dim(qid, field, title=None, desc="", tags=("Dimension",)):
    title = title or field
    return {"qInfo": {"qId": qid, "qType": "dimension"},
            "qDim": {"qGrouping": "N", "qFieldDefs": [field], "qFieldLabels": [title], "title": title},
            "qMetaDef": {"title": title, "description": desc, "tags": list(tags)}}


def _drill(qid, fields, title, desc="", tags=("Drill-down",)):
    return {"qInfo": {"qId": qid, "qType": "dimension"},
            "qDim": {"qGrouping": "H", "qFieldDefs": list(fields), "qFieldLabels": list(fields), "title": title},
            "qMetaDef": {"title": title, "description": desc, "tags": list(tags)}}


def master_dimensions(fields: set[str]) -> list[dict]:
    """fields = every field in the reloaded model (used for hierarchy levels)."""
    def levels(prefix):
        lv = sorted((f for f in fields if f.startswith(prefix + " ") and f[len(prefix) + 1:].isdigit()),
                    key=lambda f: int(f.rsplit(" ", 1)[1]))
        return lv

    dims = [
        _dim("d_year", "Year", tags=("Calendar",)),
        _dim("d_quarter", "Quarter", tags=("Calendar",)),
        _dim("d_yq", "Year-Quarter", tags=("Calendar",)),
        _dim("d_ym", "Year-Month", tags=("Calendar",)),
        _dim("d_date", "Date", tags=("Calendar",)),
        _dim("d_fy", "Fiscal Year", tags=("Calendar", "Fiscal")),
        _dim("d_fyq", "Fiscal Year-Quarter", tags=("Calendar", "Fiscal")),
        _dim("d_asof", "As-Of Month", desc="Rolling-window end month (as-of calendar)", tags=("Calendar",)),
        _drill("dd_cal", ["Year", "Quarter", "Year-Month", "Date"], "Calendar (drill)", tags=("Calendar",)),
        _drill("dd_fiscal", ["Fiscal Year", "Fiscal Quarter", "Year-Month"], "Fiscal Calendar (drill)",
               tags=("Calendar", "Fiscal")),
        _dim("d_channel", "Sales Channel", tags=("Sales",)),
        _drill("dd_territory", ["Territory Group", "Territory Country", "Territory Region"], "Territory (drill)",
               tags=("Geography",)),
        _dim("d_tgroup", "Territory Group", tags=("Geography",)),
        _dim("d_tcountry", "Territory Country", tags=("Geography",)),
        _dim("d_tregion", "Territory Region", tags=("Geography",)),
        _drill("dd_product", ["Product Category", "Product Subcategory", "Product"], "Product (drill)",
               tags=("Product",)),
        _dim("d_pcat", "Product Category", tags=("Product",)),
        _dim("d_psub", "Product Subcategory", tags=("Product",)),
        _dim("d_product", "Product", tags=("Product",)),
        _dim("d_pline", "Product Line", tags=("Product",)),
        _dim("d_customer", "Customer", tags=("Customer",)),
        _dim("d_ccountry", "Customer Country", tags=("Customer", "Geography")),
        _dim("d_rfm", "RFM Segment", desc="Recency/Frequency/Monetary segment", tags=("Customer",)),
        _dim("d_income", "Income Band", tags=("Customer",)),
        _dim("d_age", "Customer Age Band", tags=("Customer",)),
        _dim("d_newret", "New vs Returning", tags=("Customer",)),
        _dim("d_cohort", "Cohort Year", tags=("Customer",)),
        _dim("d_msince", "Months Since First Order", tags=("Customer",)),
        _dim("d_ovband", "Order Value Band", tags=("Sales",)),
        _dim("d_reason", "Sales Reason", tags=("Customer",)),
        _dim("d_reseller", "Reseller", tags=("Reseller",)),
        _dim("d_bustype", "Reseller Business Type", tags=("Reseller",)),
        _dim("d_ressize", "Reseller Size Band", tags=("Reseller",)),
        _dim("d_employee", "Employee", tags=("Salesforce",)),
        _dim("d_manager", "Manager (Team Roll-up)", tags=("Salesforce",)),
        _dim("d_promotype", "Promotion Type", tags=("Sales",)),
        _dim("d_pnl", "P&L Statement Line", tags=("Finance",)),
        _dim("d_pnlline", "P&L Line", tags=("Finance",)),
        _dim("d_org", "Organization", tags=("Finance",)),
        _dim("d_dept", "Department Group", tags=("Finance",)),
        _dim("d_scenario", "Scenario", tags=("Finance",)),
        _dim("d_ccy", "Currency Code", tags=("Finance",)),
        _dim("d_shift", "CC Shift", tags=("Operations",)),
        _dim("d_facttype", "FactType", tags=("Model",)),
        _dim("d_datetype", "DateType", tags=("Model",)),
    ]
    org = levels("Org Level")
    if org:
        dims.append(_drill("dd_org", org, "Management Hierarchy (drill)", tags=("Salesforce",)))
    ent = levels("Entity Level")
    if ent:
        dims.append(_drill("dd_entity", ent, "Legal Entity (drill)", tags=("Finance",)))
    acc = levels("Account Level")
    if acc:
        dims.append(_drill("dd_account", acc, "Chart of Accounts (drill)", tags=("Finance",)))
    return dims


# --------------------------------------------------------------------------------------
# Hypercube helpers
# --------------------------------------------------------------------------------------
def D(ref: str, topn: int | None = None, label: str | None = None) -> dict:
    """Dimension: 'd_xxx' / 'dd_xxx' -> master item, anything else -> field name."""
    if ref.startswith(("d_", "dd_")):
        d = {"qLibraryId": ref, "qDef": {"autoSort": True, "othersLabel": "Others"}}
    else:
        d = {"qDef": {"qFieldDefs": [ref], "qFieldLabels": [label or ref], "autoSort": True,
                      "othersLabel": "Others"}}
    d["qNullSuppression"] = True
    if topn:
        d["qOtherTotalSpec"] = {"qOtherMode": "OTHER_COUNTED", "qOtherCounted": {"qv": str(topn)},
                                "qSuppressOther": True, "qOtherSortMode": "OTHER_SORT_DESCENDING"}
    return d


def M(name: str, **extra) -> dict:
    """Master measure reference by expression-library name (e.g. 'vE_Sales')."""
    m = {"qLibraryId": f"m_{name}", "qDef": {"numFormatFromTemplate": True, "autoSort": True},
         "qSortBy": {"qSortByNumeric": -1}}
    _merge(m, extra)
    return m


def MI(expr: str, label: str, fmt: str = "money", **extra) -> dict:
    """Inline measure."""
    m = {"qDef": {"qDef": expr, "qLabel": label, "qNumFormat": FORMATS[fmt], "isCustomFormatted": True,
                  "numFormatFromTemplate": False, "autoSort": True},
         "qSortBy": {"qSortByNumeric": -1}}
    _merge(m, extra)
    return m


def _merge(base: dict, extra: dict) -> None:
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v


def hypercube(dims, meas, mode="S", sort_by_measure=False, extra=None) -> dict:
    n = len(dims) + len(meas)
    order = list(range(n))
    if sort_by_measure and meas:
        order = [len(dims)] + [i for i in range(n) if i != len(dims)]
        for d in dims:
            d["qDef"]["autoSort"] = False
        meas[0]["qDef"]["autoSort"] = False
    hc = {"qDimensions": dims, "qMeasures": meas, "qMode": mode, "qInterColumnSortOrder": order,
          "qSuppressZero": False, "qSuppressMissing": True,
          "qInitialDataFetch": [{"qTop": 0, "qLeft": 0, "qWidth": max(n, 1), "qHeight": max(1, 10000 // max(n, 1))}]}
    if extra:
        hc.update(extra)
    return hc


def _viz(qid, vtype, title, hc=None, subtitle="", footnote="", **props) -> dict:
    p = {"qInfo": {"qId": qid, "qType": vtype}, "visualization": vtype, "version": "1",
         "showTitles": True, "title": title, "subtitle": subtitle, "footnote": footnote}
    if hc is not None:
        p["qHyperCubeDef"] = hc
    p.update(props)
    return p


# ---- visual factories -----------------------------------------------------------------
def kpi(qid, main: dict, compare: dict | None = None, title=""):
    meas = [main] + ([compare] if compare else [])
    return _viz(qid, "kpi", title, hypercube([], meas), showTitles=bool(title),
                showMeasureTitle=True, textAlign="center", fontSize="M",
                layoutBehavior="responsive")


def bar(qid, title, dims, meas, horizontal=False, stacked=False, sort_by_measure=False, color=C_PRIMARY,
        labels=True, subtitle="", footnote=""):
    color_def = ({"auto": False, "mode": "primary", "paletteColor": {"color": color, "index": -1}}
                 if len(meas) == 1 and len(dims) == 1 else {"auto": True})
    return _viz(qid, "barchart", title, hypercube(dims, meas, sort_by_measure=sort_by_measure),
                subtitle=subtitle, footnote=footnote,
                orientation="horizontal" if horizontal else "vertical",
                barGrouping={"grouping": "stacked" if stacked else "grouped"},
                dataPoint={"showLabels": labels},
                gridLines={"auto": True},
                color=color_def,
                legend={"show": len(meas) > 1 or len(dims) > 1, "dock": "auto", "showTitle": True},
                dimensionAxis={"show": "all", "dock": "near"},
                measureAxis={"show": "all", "dock": "near", "spacing": 1, "autoMinMax": True})


def combo(qid, title, dims, series: list[tuple[dict, str, int]], subtitle="", footnote=""):
    """series: [(measure, 'bar'|'line'|'marker', axis 0/1), ...]"""
    meas = []
    for m, typ, axis in series:
        m["series"] = {"type": typ, "axis": axis, "marker": "circle"}
        meas.append(m)
    return _viz(qid, "combochart", title, hypercube(dims, meas), subtitle=subtitle, footnote=footnote,
                color={"auto": True}, legend={"show": True, "dock": "bottom"},
                dataPoint={"showLabels": False}, gridLines={"auto": True},
                dimensionAxis={"show": "all", "dock": "near"},
                measureAxis={"show": "all", "dock": "near", "autoMinMax": True})


def line(qid, title, dims, meas, subtitle="", footnote="", area=False):
    return _viz(qid, "linechart", title, hypercube(dims, meas), subtitle=subtitle, footnote=footnote,
                lineType="area" if area else "line",
                dataPoint={"show": True, "showLabels": False},
                color={"auto": True}, legend={"show": True, "dock": "bottom"},
                dimensionAxis={"show": "all", "dock": "near", "continuousAuto": False},
                measureAxis={"show": "all", "dock": "near", "autoMinMax": True})


def pie(qid, title, dim, meas, subtitle=""):
    return _viz(qid, "piechart", title, hypercube([dim], [meas], sort_by_measure=True), subtitle=subtitle,
                donutHole=True, dimensionTitle=True, dataPoint={"labelMode": "share"},
                color={"auto": True}, legend={"show": True, "dock": "auto"})


def treemap(qid, title, dims, meas, subtitle=""):
    return _viz(qid, "treemap", title, hypercube(dims, [meas], sort_by_measure=True), subtitle=subtitle,
                color={"auto": True}, labels={"auto": True, "headers": True, "overlay": True, "leaves": True})


def scatter(qid, title, dim, x, y, size=None, subtitle="", footnote=""):
    meas = [x, y] + ([size] if size else [])
    return _viz(qid, "scatterplot", title, hypercube([dim], meas), subtitle=subtitle, footnote=footnote,
                color={"auto": True}, dataPoint={"bubbleSizes": 6},
                labels={"mode": 1}, legend={"show": False},
                xAxis={"show": "all", "dock": "near", "autoMinMax": True},
                yAxis={"show": "all", "dock": "near", "autoMinMax": True})


def table(qid, title, dims, meas, sort_by_measure=True, subtitle="", footnote=""):
    return _viz(qid, "table", title, hypercube(dims, meas, sort_by_measure=sort_by_measure),
                subtitle=subtitle, footnote=footnote,
                totals={"show": True, "position": "top", "label": "Totals"},
                scrolling={"keepFirstColumnInView": True})


def pivot(qid, title, rows, cols, meas, subtitle="", footnote=""):
    hc = hypercube(rows + cols, meas, mode="P",
                   extra={"qNoOfLeftDims": len(rows), "qAlwaysFullyExpanded": True,
                          "qShowTotalsAbove": True, "qIndentMode": False})
    hc["qInitialDataFetch"] = [{"qTop": 0, "qLeft": 0, "qWidth": 50, "qHeight": 200}]
    return _viz(qid, "pivot-table", title, hc, subtitle=subtitle, footnote=footnote)


def waterfall(qid, title, steps: list[tuple[dict, str, str | None]], subtitle=""):
    """steps: [(measure, 'NORMAL'|'INVERSE', subtotal_label_or_None), ...]"""
    meas = []
    for m, vtype, sub in steps:
        m["qDef"]["valueType"] = vtype
        m["qDef"]["subtotal"] = {"enable": sub is not None, "label": sub or ""}
        meas.append(m)
    return _viz(qid, "waterfallchart", title, hypercube([], meas), subtitle=subtitle,
                dataPoint={"showLabels": True}, gridLines={"auto": True},
                color={"positiveValue": {"paletteColor": {"color": C_GOOD, "index": -1}},
                       "negativeValue": {"paletteColor": {"color": C_BAD, "index": -1}},
                       "subtotal": {"paletteColor": {"color": C_PRIMARY, "index": -1}}},
                legend={"show": True})


def gauge(qid, title, meas, lo=0.0, hi=1.5, bands=(0.9, 1.0)):
    return _viz(qid, "gauge", title, hypercube([], [meas]),
                gaugetype="radial", measureAxis={"min": lo, "max": hi, "show": "all"},
                useSegments=True,
                segmentInfo={"limits": [{"value": bands[0], "gradient": False},
                                        {"value": bands[1], "gradient": False}],
                             "paletteColors": [{"color": C_BAD, "index": -1}, {"color": C_WARN, "index": -1},
                                               {"color": C_GOOD, "index": -1}]})


def text(qid, markdown):
    return _viz(qid, "text-image", "", None, showTitles=False, markdown=markdown)


def filterpane(qid, fields: list[str]):
    """Returns (filterpane props, [listbox child props])."""
    pane = _viz(qid, "filterpane", "", None, showTitles=False, qChildListDef={"qData": {}})
    children = []
    for i, f in enumerate(fields):
        lo = {"qShowAlternatives": True,
              "qInitialDataFetch": [{"qTop": 0, "qLeft": 0, "qWidth": 1, "qHeight": 10000}]}
        if f.startswith(("d_", "dd_")):
            lo["qLibraryId"] = f
            lo["qDef"] = {"qSortCriterias": [{"qSortByState": 1, "qSortByNumeric": 1, "qSortByAscii": 1,
                                              "qSortByLoadOrder": 1}]}
        else:
            lo["qDef"] = {"qFieldDefs": [f], "qFieldLabels": [f],
                          "qSortCriterias": [{"qSortByState": 1, "qSortByNumeric": 1, "qSortByAscii": 1,
                                              "qSortByLoadOrder": 1}]}
        children.append({"qInfo": {"qId": f"{qid}-lb{i}", "qType": "listbox"}, "visualization": "listbox",
                         "qListObjectDef": lo, "title": f, "showTitles": True})
    return pane, children


# --------------------------------------------------------------------------------------
# Sheets  (24 x 12 grid; cell = (object, col, row, colspan, rowspan))
# --------------------------------------------------------------------------------------
def color_attr(expr: str, attr: str = "cellForegroundColor") -> dict:
    return {"qAttributeExpressions": [{"qExpression": expr, "qLibraryId": "", "qAttribute": True, "id": attr}]}


def sheets() -> list[dict]:
    S = []

    # 1 ---------------------------------------------------------------- Executive Overview
    S.append({"id": "sh-exec", "title": "Executive Overview",
              "desc": "Headline KPIs vs prior year, monthly trend, channel / territory / product mix",
              "cells": [
        (kpi("exec-k1", M("vE_SalesCYTD"), M("vE_SalesPYTD")), 0, 0, 4, 2),
        (kpi("exec-k2", M("vE_SalesYTDGrowth")), 4, 0, 4, 2),
        (kpi("exec-k3", M("vE_GMPct"), M("vE_GMPctPY")), 8, 0, 4, 2),
        (kpi("exec-k4", M("vE_Orders")), 12, 0, 4, 2),
        (kpi("exec-k5", M("vE_Customers")), 16, 0, 4, 2),
        (kpi("exec-k6", M("vE_FinNetIncome"), M("vE_FinNetIncomeBud")), 20, 0, 4, 2),
        (combo("exec-trend", "Monthly sales vs last year & gross margin %", [D("d_ym")],
               [(M("vE_Sales"), "bar", 0), (M("vE_SalesPY"), "line", 0), (M("vE_GMPct"), "line", 1)],
               subtitle="Order-date view | LY = same months one year earlier"), 0, 2, 16, 5),
        (pie("exec-channel", "Sales mix by channel", D("d_channel"), M("vE_Sales")), 16, 2, 8, 5),
        (treemap("exec-territory", "Sales by territory", [D("d_tgroup"), D("d_tcountry")], M("vE_Sales")),
         0, 7, 8, 5),
        (bar("exec-category", "Sales by category & channel", [D("d_pcat"), D("d_channel")], [M("vE_Sales")],
             stacked=True, sort_by_measure=True), 8, 7, 8, 5),
        (bar("exec-top10", "Top 10 products", [D("d_product", topn=10)], [M("vE_Sales")], horizontal=True,
             sort_by_measure=True), 16, 7, 8, 5),
    ]})

    # 2 ---------------------------------------------------------------- Sales Performance
    fp, fpc = filterpane("sales-fp", ["d_year", "d_fy", "d_channel", "d_tgroup", "d_pcat", "d_promotype",
                                      "d_ovband"])
    S.append({"id": "sh-sales", "title": "Sales Performance",
              "desc": "Territory & channel performance, rolling 12 months, order-value bands",
              "cells": [
        ((fp, fpc), 0, 0, 4, 12),
        (kpi("sales-k1", M("vE_Sales"), M("vE_SalesPY")), 4, 0, 4, 2),
        (kpi("sales-k2", M("vE_SalesYoY")), 8, 0, 4, 2),
        (kpi("sales-k3", M("vE_AOV")), 12, 0, 4, 2),
        (kpi("sales-k4", M("vE_DiscountPct")), 16, 0, 4, 2),
        (kpi("sales-k5", M("vE_SalesR12"), M("vE_SalesPR12")), 20, 0, 4, 2),
        (line("sales-r12", "Rolling 12-month sales vs prior rolling 12", [D("d_asof")],
              [M("vE_SalesR12AsOf"), M("vE_SalesR12AsOfPY")],
              subtitle="As-of calendar: each point = 12 months ending in that month"), 4, 2, 10, 5),
        (combo("sales-region", "Sales & YoY growth by territory region", [D("d_tregion")],
               [(M("vE_Sales", qSortBy={"qSortByNumeric": -1}), "bar", 0), (M("vE_SalesYoY"), "marker", 1)]),
         14, 2, 10, 5),
        (pivot("sales-pivot", "Territory x year", [D("d_tgroup"), D("d_tcountry")], [D("d_year")],
               [M("vE_Sales"), M("vE_GMPct")]), 4, 7, 12, 5),
        (bar("sales-ovband", "Sales by order-value band", [D("d_ovband"), D("d_channel")], [M("vE_Sales")],
             stacked=True, subtitle="Band from IntervalMatch on order totals"), 16, 7, 8, 5),
    ]})

    # 3 ---------------------------------------------------------------- Product & Profitability
    fp, fpc = filterpane("prod-fp", ["d_year", "d_pcat", "d_psub", "d_pline", "Product Class",
                                     "Product Color", "Product Version Status"])
    S.append({"id": "sh-product", "title": "Product & Profitability",
              "desc": "Margin structure by sub-category and product, price realisation",
              "cells": [
        ((fp, fpc), 0, 0, 4, 12),
        (kpi("prod-k1", M("vE_GP")), 4, 0, 4, 2),
        (kpi("prod-k2", M("vE_GMPct"), M("vE_GMPctPY")), 8, 0, 4, 2),
        (kpi("prod-k3", M("vE_Units")), 12, 0, 4, 2),
        (kpi("prod-k4", M("vE_ASP")), 16, 0, 4, 2),
        (kpi("prod-k5", M("vE_DiscountPct")), 20, 0, 4, 2),
        (scatter("prod-scatter", "Sub-category: sales vs gross margin %", D("d_psub"),
                 M("vE_Sales"), M("vE_GMPct"), M("vE_Units"),
                 subtitle="Bubble size = units sold"), 4, 2, 10, 6),
        (treemap("prod-tree", "Sales by category > sub-category > product",
                 [D("d_pcat"), D("d_psub"), D("d_product")], M("vE_Sales")), 14, 2, 10, 6),
        (table("prod-table", "Product profitability",
               [D("d_product"), D("Product SKU"), D("d_psub")],
               [M("vE_Sales"), M("vE_Units"), M("vE_GP"),
                M("vE_GMPct", **color_attr(
                    f"If($(vE_GMPct) < 0, '{C_BAD}', If($(vE_GMPct) < 0.2, '{C_WARN}', '{C_GOOD}'))")),
                MI("Only([Current List Price])", "Current List Price", "money2"),
                M("vE_DiscountPct")]), 4, 8, 20, 4),
    ]})

    # 4 ---------------------------------------------------------------- Customer Analytics
    retention_expr = (
        "Count({<$(vSetTxn),$(vSetIS),[Months Since First Order]={\"<=12\"}>} DISTINCT [%CustomerKey])"
        " / Count(TOTAL <[Cohort Year]> {<$(vSetTxn),$(vSetIS),[Months Since First Order]={0}>}"
        " DISTINCT [%CustomerKey])")
    retention = MI(retention_expr, "Retention %", "pct",
                   **color_attr(f"ColorMix1(Sqrt(RangeMin(1, RangeMax(0, {retention_expr}))), "
                                f"RGB(255,255,255), RGB(31,78,121))", "cellBackgroundColor"))
    fp, fpc = filterpane("cust-fp", ["d_year", "d_ccountry", "d_rfm", "d_income", "d_age", "Education",
                                     "Customer Gender", "Commute Distance"])
    S.append({"id": "sh-customer", "title": "Customer Analytics",
              "desc": "RFM segmentation, cohort retention, demographics, purchase reasons",
              "cells": [
        ((fp, fpc), 0, 0, 4, 12),
        (kpi("cust-k1", M("vE_Customers")), 4, 0, 4, 2),
        (kpi("cust-k2", M("vE_NewCustomers")), 8, 0, 4, 2),
        (kpi("cust-k3", M("vE_RepeatRate")), 12, 0, 4, 2),
        (kpi("cust-k4", M("vE_SalesPerCustomer")), 16, 0, 4, 2),
        (kpi("cust-k5", M("vE_AvgCLV")), 20, 0, 4, 2),
        (combo("cust-rfm", "RFM segments: customers & lifetime value", [D("d_rfm")],
               [(M("vE_CustomerBase"), "bar", 0), (M("vE_AvgCLV"), "marker", 1)],
               subtitle="Segments scored in the transform tier (quintile R & M, threshold F)"), 4, 2, 10, 5),
        (bar("cust-demo", "Internet sales by income band & age band", [D("d_income"), D("d_age")],
             [M("vE_SalesIS")], stacked=True), 14, 2, 10, 5),
        (pivot("cust-cohort", "Cohort retention (customers active n months after first order)",
               [D("d_cohort")], [D("d_msince")], [retention],
               subtitle="Rows: year of first order | columns: months since first order (0-12)"), 4, 7, 13, 5),
        (bar("cust-reason", "Purchase reasons (many-to-many bridge)", [D("d_reason")],
             [M("vE_ReasonLines")], horizontal=True, sort_by_measure=True, color=C_ACCENT), 17, 7, 7, 5),
    ]})

    # 5 ---------------------------------------------------------------- Reseller & Salesforce
    fp, fpc = filterpane("rep-fp", ["d_fy", "d_manager", "d_employee", "d_bustype", "d_ressize", "d_tgroup"])
    attain_color = (f"If($(vE_QuotaAttain) >= 1, '{C_GOOD}', If($(vE_QuotaAttain) >= 0.9, '{C_WARN}', "
                    f"'{C_BAD}'))")
    S.append({"id": "sh-reseller", "title": "Reseller & Salesforce",
              "desc": "Quota attainment by rep / manager team, reseller segments",
              "cells": [
        ((fp, fpc), 0, 0, 4, 12),
        (kpi("rep-k1", M("vE_SalesRS")), 4, 0, 4, 2),
        (kpi("rep-k2", M("vE_Quota")), 8, 0, 4, 2),
        (kpi("rep-k3", M("vE_QuotaGap")), 12, 0, 4, 2),
        (kpi("rep-k4", M("vE_Resellers")), 16, 0, 4, 2),
        (kpi("rep-k5", M("vE_SalesPerReseller")), 20, 0, 4, 2),
        (combo("rep-trend", "Reseller sales vs quota by fiscal quarter", [D("d_fyq")],
               [(M("vE_SalesRS"), "bar", 0), (M("vE_Quota"), "line", 0), (M("vE_QuotaAttain"), "marker", 1)]),
         4, 2, 13, 5),
        (gauge("rep-gauge", "Quota attainment", M("vE_QuotaAttain")), 17, 2, 7, 5),
        (table("rep-table", "Sales-rep scorecard",
               [D("d_employee"), D("Employee Home Territory"), D("Reports To")],
               [M("vE_SalesRS"), M("vE_Quota"), M("vE_QuotaAttain", **color_attr(attain_color)),
                M("vE_GMPct")],
               footnote="Select a manager in 'Manager (Team Roll-up)' to see the whole team"), 4, 7, 12, 5),
        (bar("rep-segment", "Reseller sales by business type & size", [D("d_bustype"), D("d_ressize")],
             [M("vE_SalesRS")], stacked=True), 16, 7, 8, 5),
    ]})

    # 6 ---------------------------------------------------------------- Inventory
    fp, fpc = filterpane("inv-fp", ["d_year", "d_ym", "d_pcat", "d_psub", "d_pline"])
    S.append({"id": "sh-inventory", "title": "Inventory Health",
              "desc": "Semi-additive stock KPIs, flows, stock cover and reorder exceptions",
              "cells": [
        ((fp, fpc), 0, 0, 4, 12),
        (kpi("inv-k1", M("vE_InvValue")), 4, 0, 4, 2),
        (kpi("inv-k2", M("vE_UnitsOnHand")), 8, 0, 4, 2),
        (kpi("inv-k3", M("vE_DaysOfSupply")), 12, 0, 4, 2),
        (kpi("inv-k4", M("vE_StockTurns")), 16, 0, 4, 2),
        (kpi("inv-k5", M("vE_SKUsBelowROP")), 20, 0, 4, 2),
        (combo("inv-trend", "Month-end inventory value & stock flows", [D("d_ym")],
               [(M("vE_InvValueME"), "bar", 0), (M("vE_UnitsIn"), "line", 1), (M("vE_UnitsOut"), "line", 1)],
               subtitle="Inventory value is semi-additive: shown per month-end snapshot"), 4, 2, 12, 5),
        (bar("inv-cat", "Closing inventory value by category & product line", [D("d_pcat"), D("d_pline")],
             [M("vE_InvValue")], stacked=True, horizontal=True), 16, 2, 8, 5),
        (table("inv-table", "Stock position at latest snapshot",
               [D("d_product"), D("d_psub")],
               [M("vE_UnitsOnHand"),
                MI("Only([Reorder Point])", "Reorder Point", "int"),
                MI("Only([Safety Stock Level])", "Safety Stock", "int"),
                M("vE_DaysOfSupply"),
                MI(f"If($(vE_UnitsOnHand) < Only([Safety Stock Level]), 'Critical', "
                   f"If($(vE_UnitsOnHand) < Only([Reorder Point]), 'Reorder', 'OK'))", "Status", "int",
                   **color_attr(f"If($(vE_UnitsOnHand) < Only([Safety Stock Level]), '{C_BAD}', "
                                f"If($(vE_UnitsOnHand) < Only([Reorder Point]), '{C_WARN}', '{C_GOOD}'))")),
                M("vE_InvValue")]), 4, 7, 20, 5),
    ]})

    # 7 ---------------------------------------------------------------- Finance P&L
    opex_bud = MI("Sum({<$(vSetTxn),$(vSetFin),$(vSetBudget),[P&L Line]={'Operating Expenses'}>} "
                  "[Finance Amount] * [Rollup Sign])", "Opex Budget", "money")
    fp, fpc = filterpane("fin-fp", ["d_fy", "d_fyq", "d_org", "d_dept", "Organization Currency"])
    S.append({"id": "sh-finance", "title": "Finance - P&L",
              "desc": "Income statement from the GL with signed account roll-up, budget variance, consolidation",
              "cells": [
        ((fp, fpc), 0, 0, 4, 12),
        (kpi("fin-k1", M("vE_FinNetSales")), 4, 0, 4, 2),
        (kpi("fin-k2", M("vE_FinGM")), 8, 0, 4, 2),
        (kpi("fin-k3", M("vE_FinOpProfit")), 12, 0, 4, 2),
        (kpi("fin-k4", M("vE_FinNetIncome"), M("vE_FinNetIncomeBud")), 16, 0, 4, 2),
        (kpi("fin-k5", M("vE_FinNetMargin")), 20, 0, 4, 2),
        (waterfall("fin-waterfall", "Income statement bridge (actual)", [
            (M("vE_FinNetSales"), "NORMAL", None),
            (M("vE_FinCOGS"), "INVERSE", "Gross Margin"),
            (M("vE_FinOpex"), "INVERSE", "Operating Profit"),
            (M("vE_FinOther"), "NORMAL", None),
            (M("vE_FinTaxes"), "INVERSE", "Net Income"),
        ], subtitle="Every line derived from leaf postings x roll-up sign"), 4, 2, 9, 5),
        (pivot("fin-pnl", "P&L statement: actual vs budget", [D("d_pnl")], [D("d_fy")],
               [M("vE_FinActual"), M("vE_FinBudget"),
                M("vE_FinVarPct", **color_attr(
                    f"If($(vE_FinVarPct) * If(Only([P&L Statement Line]) = 'Total Cost of Sales' or "
                    f"Only([P&L Statement Line]) = 'Operating Expenses' or Only([P&L Statement Line]) = 'Taxes' "
                    f"or Only([P&L Statement Line]) = 'Returns and Adjustments' or "
                    f"Only([P&L Statement Line]) = 'Discounts', -1, 1) >= 0, '{C_GOOD}', '{C_BAD}')"))]),
         13, 2, 11, 5),
        (bar("fin-opex", "Operating expenses by department: actual vs budget", [D("d_dept")],
             [M("vE_FinOpex"), opex_bud], horizontal=True), 4, 7, 10, 5),
        (line("fin-ni", "Net income: actual vs budget vs consolidated", [D("d_ym")],
              [M("vE_FinNetIncome"), M("vE_FinNetIncomeBud"), M("vE_FinNetIncomeCons")],
              subtitle="Consolidated = USD x effective ownership % along the entity path"), 14, 7, 10, 5),
    ]})

    # 8 ---------------------------------------------------------------- Operations
    S.append({"id": "sh-ops", "title": "Operations & Fulfilment",
              "desc": "Order fulfilment (canonical ship / due dates), call centre, surveys, FX",
              "cells": [
        (kpi("ops-k1", M("vE_DaysToShip")), 0, 0, 4, 2),
        (kpi("ops-k2", M("vE_LatePct")), 4, 0, 4, 2),
        (kpi("ops-k3", M("vE_CCCalls")), 8, 0, 4, 2),
        (kpi("ops-k4", M("vE_CCServiceGrade")), 12, 0, 4, 2),
        (kpi("ops-k5", M("vE_CCConversion")), 16, 0, 4, 2),
        (kpi("ops-k6", M("vE_Surveys")), 20, 0, 4, 2),
        (line("ops-dates", "Same sales, three date roles (canonical calendar)", [D("d_ym")],
              [M("vE_Sales"), M("vE_SalesShip"), M("vE_SalesDue")],
              subtitle="DateType = Transaction / Ship / Due on ONE shared calendar"), 0, 2, 10, 5),
        (bar("ops-shift", "Call centre by shift", [D("d_shift")],
             [M("vE_CCCalls"), M("vE_CCOrders"), M("vE_CCIssues")]), 10, 2, 7, 5),
        (combo("ops-sg", "Daily service grade & calls per operator", [D("d_date")],
               [(M("vE_CCCallsPerOp"), "bar", 0), (M("vE_CCServiceGrade"), "line", 1)]), 17, 2, 7, 5),
        (line("ops-fx", "FX: USD per unit of currency (monthly avg)", [D("d_ym"), D("d_ccy")],
              [MI("Avg({<$(vSetTxn),$(vSetFX),[Currency Code]={'EUR','GBP','CAD','AUD'}>} [FX Average Rate])",
                  "FX Avg Rate", "rate")]), 0, 7, 12, 5),
        (bar("ops-survey", "Survey responses by product sub-category", [D("d_psub")], [M("vE_Surveys")],
             horizontal=True, sort_by_measure=True, color=C_ACCENT,
             subtitle="Survey facts join the product dimension via sub-category placeholders"), 12, 7, 12, 5),
    ]})

    # 9 ---------------------------------------------------------------- Data model & lineage
    S.append({"id": "sh-model", "title": "Data Model & Lineage",
              "desc": "Reload lineage of all tiers, fact composition and date coverage (QA)",
              "cells": [
        (table("mdl-log", "Reload lineage (Extract > Transform > Model)",
               [D("Log Tier"), D("Log Step"), D("Log Table"), D("Log Timestamp")],
               [MI("Sum([Log Rows])", "Rows", "int"), MI("Max([Log Fields])", "Fields", "int"),
                MI("Sum([Log Seconds])", "Seconds", "num2")], sort_by_measure=False), 0, 0, 14, 12),
        (bar("mdl-facts", "Concatenated fact composition", [D("d_facttype")], [M("vE_FactRows")],
             horizontal=True, sort_by_measure=True), 14, 0, 10, 5),
        (table("mdl-dates", "Fact coverage by date role",
               [D("d_facttype"), D("d_datetype")],
               [MI("Count(DateType)", "Bridge Rows", "int"),
                MI("Min([Date])", "First Date", "date"), MI("Max([Date])", "Last Date", "date")],
               sort_by_measure=False), 14, 5, 10, 7),
    ]})

    for i, s in enumerate(S, start=1):
        s["rank"] = i
    return S
