"""Turn an allocation Result into tables and write CSV, JSON, xlsx and HTML outputs."""

from __future__ import annotations

from pathlib import Path

from .allocate import Result
from .anomaly import Anomaly
from .export import write_csv, write_json, write_xlsx
from .money import cents_str, round_half_up_cents
from .report_html import render_html


def flow_rows(result: Result, view: str) -> list[dict]:
    return [{"view": view, "month": f.month, "pool": f.pool, "target": f.target, "method": f.method,
             "share_pct": f"{float(f.weight) * 100:.4f}", "amount": cents_str(round_half_up_cents(f.amount)), "note": f.note}
            for f in result.flows[view]]


def coverage_summary(result: Result) -> dict:
    """Coverage % by month overall, by month x team, by month x service (cost-weighted)."""
    from decimal import Decimal

    agg: dict[str, dict] = {"month": {}, "team": {}, "service": {}}
    for r in result.coverage:
        c, t = Decimal(r["cost"]), Decimal(r["tagged"])
        for kind, key in (("month", (r["month"],)), ("team", (r["month"], r["team"])), ("service", (r["month"], r["service"]))):
            a = agg[kind].setdefault(key, [Decimal(0), Decimal(0)])
            a[0] += c
            a[1] += t
    out = {}
    for kind, d in agg.items():
        rows = []
        for key, (c, t) in sorted(d.items()):
            row = {"month": key[0]}
            if kind != "month":
                row[kind] = key[1]
            row.update(cost=f"{c:.2f}", tagged=f"{t:.2f}", coverage_pct=f"{t / c * 100:.1f}" if c > 0 else "")
            rows.append(row)
        out[kind] = rows
    return out


def payload(result: Result, anomalies: list[Anomaly], *, title: str = "Cost allocation", view: str = "amortized", lint: list | None = None,
            source: str = "") -> dict:
    cov = coverage_summary(result)
    return {
        "title": title,
        "source": source,
        "view": view,
        "months": result.months,
        "teams": result.teams,
        "showback": result.showback,
        "recon": result.recon,
        "flows": {v: flow_rows(result, v) for v in result.flows},
        "notes": result.notes,
        "rule_stats": result.rule_stats,
        "coverage": cov,
        "coverage_detail": result.coverage,
        "top_untagged": result.top_untagged,
        "top_unallocated": result.top_unallocated,
        "untagged_exact": result.untagged_exact,
        "unallocated_exact": result.unallocated_exact,
        "amortization": result.amortization,
        "anomalies": [a.to_dict() for a in anomalies],
        "read": {"rows": result.read.rows, "accepted": result.read.accepted, "rejected": result.read.rejected,
                 "errors": [{"line": n, "error": m} for n, m in result.read.errors]},
        "billed": {m: cents_str(round_half_up_cents(v)) for m, v in sorted(result.billed.items())},
        "invalid_tag_lines": result.invalid_tag_lines,
        "budgets_given": result.budgets_given,
        "lint": [{"level": i.level, "where": i.where, "message": i.message} for i in (lint or [])],
    }


def write_all(out: str | Path, result: Result, anomalies: list[Anomaly], *, formats: set[str], title: str = "Cost allocation",
              view: str = "amortized", lint: list | None = None, source: str = "") -> list[Path]:
    out = Path(out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    data = payload(result, anomalies, title=title, view=view, lint=lint, source=source)
    tables = {
        "showback": result.showback["unblended"] + result.showback["amortized"],
        "reconciliation": result.recon["unblended"] + result.recon["amortized"],
        "shared_flows": data["flows"]["unblended"] + data["flows"]["amortized"],
        "rule_stats": result.rule_stats,
        "coverage": result.coverage,
        "coverage_by_team": data["coverage"]["team"],
        "coverage_by_service": data["coverage"]["service"],
        "top_untagged": result.top_untagged,
        "top_unallocated": result.top_unallocated,
        "anomalies": [{k: v for k, v in a.to_dict().items() if k != "series"} for a in anomalies],
        "amortization": result.amortization,
    }
    written = []
    if "csv" in formats:
        for name, rows in tables.items():
            written.append(write_csv(out / f"{name}.csv", rows))
    if "json" in formats:
        written.append(write_json(out / "report.json", data))
    if "xlsx" in formats:
        written.append(write_xlsx(out / "report.xlsx", tables))
    if "html" in formats:
        p = out / "report.html"
        p.write_text(render_html(data), encoding="utf-8")
        written.append(p)
    return written
