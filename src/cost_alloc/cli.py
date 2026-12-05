"""Command line: generate, allocate, showback, anomalies, lint-rules, eval."""

from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path

from . import __version__
from .allocate import Allocator, Result, load_budgets
from .anomaly import Params, detect
from .export import CsvSink
from .mapping import Mapping, MappingError, open_rows
from .money import MoneyError
from .rules import RulesError, lint_file, load_rules
from .shared import load_drivers

EXPLAIN_COLS = ["line", "date", "account", "service", "resource_id", "cost", "charge_type", "target", "rule", "rule_type", "reason"]


def _add_input(p: argparse.ArgumentParser) -> None:
    p.add_argument("billing", help="billing CSV (plain or gzipped)")
    p.add_argument("--rules", required=True, help="allocation rules TOML")
    p.add_argument("--mapping", help="column mapping TOML (default: generic column names)")
    p.add_argument("--drivers", help="driver table CSV: month, driver, target, value")
    p.add_argument("--budgets", help="budget CSV: month, team, budget")
    p.add_argument("--top-k", type=int, default=200, help="offender sketch size (default 200)")


def _add_anomaly(p: argparse.ArgumentParser) -> None:
    p.add_argument("--z", type=float, default=3.5, help="robust z threshold (default 3.5)")
    p.add_argument("--min-dollars", type=float, default=50.0, help="dollar floor per flag (default 50)")
    p.add_argument("--window", type=int, default=14, help="trailing window in days (default 14)")
    p.add_argument("--ramp-ratio", type=float, default=1.5, help="last-7 vs prior-21 median ratio for ramps (default 1.5)")
    p.add_argument("--include-pools", action="store_true", help="also scan shared pools (monthly fees look like spikes)")


def _params(a) -> Params:
    return Params(window=a.window, z=a.z, min_dollars=a.min_dollars, ramp_ratio=a.ramp_ratio, include_pools=a.include_pools)


def _run(a, explain: Path | None = None) -> tuple[Result, list]:
    rules = load_rules(a.rules)
    mapping = Mapping.load(a.mapping)
    sink = None
    on_line = None
    if explain:
        sink = CsvSink(explain, EXPLAIN_COLS)
        names = {r.idx: (r.name, r.type) for r in rules.rules}

        def on_line(it, target, idx, detail):
            name, typ = names.get(idx, ("", "unallocated"))
            sink.write({"line": it.line_no, "date": it.date, "account": it.account, "service": it.service, "resource_id": it.resource_id,
                        "cost": str(it.cost), "charge_type": it.charge_type, "target": target, "rule": name, "rule_type": typ, "reason": detail})
    try:
        alloc = Allocator(rules, mapping, top_k=a.top_k, on_line=on_line).consume(open_rows(a.billing))
    finally:
        if sink:
            sink.close()
    if not alloc.billed:
        raise MappingError("no usable billing lines")
    res = alloc.finalize(load_drivers(a.drivers), load_budgets(a.budgets))
    return res, rules.issues


def _table(rows: list[list[str]], right: set[int]) -> str:
    w = [max(len(str(r[i])) for r in rows) for i in range(len(rows[0]))]
    out = []
    for n, r in enumerate(rows):
        out.append("  ".join(str(c).rjust(w[i]) if i in right else str(c).ljust(w[i]) for i, c in enumerate(r)).rstrip())
        if n == 0:
            out.append("  ".join("-" * x for x in w))
    return "\n".join(out)


def _recon_ok(res: Result) -> bool:
    return all(Decimal(r["residual"]) == 0 and r["exact_match"] for v in res.recon.values() for r in v)


def cmd_generate(a) -> int:
    from .generate import Spec, build, write

    spec = build(Spec(seed=a.seed, days=a.days, scale=a.scale))
    paths = write(a.out, spec)
    for k, p in paths.items():
        print(f"{k:8} {p}")
    print(f"{len(spec.planted)} planted anomalies, {len(spec.resources)} resources, all ids are fictional (accounts end in -example)")
    return 0


def cmd_allocate(a) -> int:
    from .report import write_all

    out = Path(a.out).expanduser()
    formats = {f.strip() for f in a.format.split(",") if f.strip()}
    if "xlsx" in formats:
        try:
            import openpyxl  # noqa: F401
        except ImportError:
            print("note: openpyxl not installed, skipping xlsx (pip install 'cost-alloc[xlsx]')", file=sys.stderr)
            formats.discard("xlsx")
    res, issues = _run(a, out / "lines_explained.csv" if a.explain else None)
    anomalies = detect(res.daily, _params(a))
    written = write_all(out, res, anomalies, formats=formats, view=a.view, lint=issues, source=Path(a.billing).name,
                        title=a.title or "Cost allocation")
    if a.explain:
        written.insert(0, out / "lines_explained.csv")
    for p in written:
        print(p)
    ok = _recon_ok(res)
    print(f"{res.read.accepted:,} lines allocated, {res.read.rejected} rejected; {len(res.months)} month(s); "
          f"reconciliation {'OK (residual 0.00 every month, both views)' if ok else 'FAILED'}; {len(anomalies)} anomaly flag(s)")
    return 0 if ok else 1


def cmd_showback(a) -> int:
    res, _ = _run(a)
    month = a.month or res.months[-1]
    if month not in res.months:
        print(f"month {month} not in data ({', '.join(res.months)})", file=sys.stderr)
        return 2
    rows = [r for r in res.showback[a.view] if r["month"] == month and (Decimal(r["total"]) != 0 or Decimal(r["direct"]) != 0)]
    rows.sort(key=lambda r: -Decimal(r["total"]))
    if a.json:
        print(json.dumps({"month": month, "view": a.view, "rows": rows, "recon": [r for r in res.recon[a.view] if r["month"] == month]}, indent=2))
        return 0
    head = ["team", "direct", "shared", "total", "vs prev", "pct"] + (["budget", "variance"] if res.budgets_given else [])
    body = [[r["team"], r["direct"], r["shared"], r["total"], r["mom_delta"], (r["mom_pct"] + "%") if r["mom_pct"] else ""]
            + ([r["budget"], r["variance"]] if res.budgets_given else []) for r in rows]
    rc = next(r for r in res.recon[a.view] if r["month"] == month)
    print(f"Showback {month} ({a.view})\n")
    print(_table([head] + body + [["TOTAL", "", "", rc["allocated"], "", ""] + (["", ""] if res.budgets_given else [])], set(range(1, len(head)))))
    print(f"\nexpected {rc['expected']}, allocated {rc['allocated']}, residual {rc['residual']}, exact {rc['exact_match']}")
    return 0


def cmd_anomalies(a) -> int:
    res, _ = _run(a)
    flags = detect(res.daily, _params(a))
    if a.json:
        print(json.dumps([{k: v for k, v in f.to_dict().items() if k != "series"} for f in flags], indent=2))
        return 0
    if not flags:
        print("no anomalies")
        return 0
    rows = [["kind", "start", "team", "service", "cost/day", "expected", "excess", "score"]]
    for f in flags:
        rows.append([f.kind, f.start, f.team, f.service, f"{f.cost:.2f}", f"{f.expected:.2f}", f"{f.excess:.2f}", f"{f.score:.2f}"])
    print(_table(rows, {4, 5, 6, 7}))
    return 0


def cmd_lint(a) -> int:
    rs, issues = lint_file(a.rules)
    for i in issues:
        print(i)
    errors = sum(i.level == "error" for i in issues)
    warns = len(issues) - errors
    if rs is not None:
        print(f"{len(rs.rules)} rules, {len(rs.pools)} pools, pool order: {' -> '.join(rs.pool_order) or '(none)'}")
    print(f"{errors} error(s), {warns} warning(s)")
    return 1 if errors or (a.strict and warns) else 0


def cmd_eval(a) -> int:
    from .evaluate import markdown, run

    params = _params(a)
    seeds = [int(s) for s in a.seeds.split(",") if s.strip()]
    ev = run(seeds, a.days, a.out, params)
    md = markdown(ev, params)
    print(md)
    if a.markdown:
        p = Path(a.markdown).expanduser()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(md, encoding="utf-8")
    ok = all(r["max_abs_residual"] == 0 and r["exact"] == r["months"] for r in ev.recon)
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="cost-alloc", description="Cloud cost allocation and showback from billing CSV exports.")
    ap.add_argument("--version", action="version", version=f"cost-alloc {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("generate", help="write a synthetic billing set with ground truth")
    g.add_argument("--out", default="out/sample")
    g.add_argument("--seed", type=int, default=7)
    g.add_argument("--days", type=int, default=90)
    g.add_argument("--scale", type=int, default=1, help="multiply resources per team")
    g.set_defaults(fn=cmd_generate)

    al = sub.add_parser("allocate", help="allocate, reconcile, and write CSV/JSON/xlsx/HTML outputs")
    _add_input(al)
    _add_anomaly(al)
    al.add_argument("--out", default="out/report")
    al.add_argument("--format", default="csv,json,xlsx,html", help="comma list of csv,json,xlsx,html")
    al.add_argument("--view", choices=["amortized", "unblended"], default="amortized", help="default view in the HTML report")
    al.add_argument("--explain", action="store_true", help="also write lines_explained.csv (one row per line, which rule and why)")
    al.add_argument("--title", help="report title")
    al.set_defaults(fn=cmd_allocate)

    s = sub.add_parser("showback", help="print team showback for one month")
    _add_input(s)
    s.add_argument("--month", help="YYYY-MM (default: last month in the data)")
    s.add_argument("--view", choices=["amortized", "unblended"], default="amortized")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_showback)

    an = sub.add_parser("anomalies", help="print daily cost anomalies per team and service")
    _add_input(an)
    _add_anomaly(an)
    an.add_argument("--json", action="store_true")
    an.set_defaults(fn=cmd_anomalies)

    li = sub.add_parser("lint-rules", help="check a rules file (exit 1 on errors)")
    li.add_argument("rules")
    li.add_argument("--strict", action="store_true", help="fail on warnings too")
    li.set_defaults(fn=cmd_lint)

    ev = sub.add_parser("eval", help="run the synthetic eval and print markdown tables")
    ev.add_argument("--seeds", default="1,2,3")
    ev.add_argument("--days", type=int, default=90)
    ev.add_argument("--out", default="out/eval", help="where the generated data sets go")
    ev.add_argument("--markdown", help="also write the tables to this file")
    _add_anomaly(ev)
    ev.set_defaults(fn=cmd_eval)
    return ap


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    try:
        return a.fn(a)
    except RulesError as e:
        for i in e.issues:
            print(i, file=sys.stderr)
        return 2
    except (MappingError, MoneyError, ValueError, FileNotFoundError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
