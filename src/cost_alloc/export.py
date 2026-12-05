"""CSV, JSON and xlsx exports. Tag values and resource names are untrusted text.

A spreadsheet treats a cell that starts with = + - @ (or a tab / carriage return) as a
formula, so text cells that start with one get a leading apostrophe. Numbers are written as
numbers and left alone, so a credit of -12.50 stays a number.
"""

from __future__ import annotations

import csv
import json
import re
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

_DANGER = ("=", "+", "-", "@", "\t", "\r")
_NUMERIC = re.compile(r"^-?\d+(\.\d+)?$")
# Columns whose values are produced by this tool as plain numbers.
NUMERIC_COLS = {"direct", "shared", "total", "mom_delta", "mom_pct", "budget", "variance", "budget_used_pct", "billed", "expected",
                "allocated", "residual", "cost", "tagged", "coverage_pct", "error_bound", "lines", "amount", "fee", "weight",
                "remainder_cents", "targets", "excess", "score", "days", "term_months", "term_days", "order", "share_pct"}


def guard(v):
    """Neutralize spreadsheet formulas in a text value."""
    if isinstance(v, str) and v.startswith(_DANGER):
        return "'" + v
    return v


def _cell(key: str, v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, (int, float, Decimal)):
        return v
    if isinstance(v, Fraction):
        return float(v)
    if key in NUMERIC_COLS and isinstance(v, str) and _NUMERIC.match(v):
        return v
    if isinstance(v, (list, tuple, dict)):
        v = json.dumps(v, default=str)
    return guard(str(v))


def write_csv(path: str | Path, rows: list[dict], columns: list[str] | None = None) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    cols = columns or (list(rows[0]) if rows else [])
    with open(p, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for r in rows:
            w.writerow([_cell(c, r.get(c)) for c in cols])
    return p


class CsvSink:
    """Streaming CSV writer for the per-line explanation file."""

    def __init__(self, path: str | Path, columns: list[str]):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = open(self.path, "w", encoding="utf-8", newline="")
        self.w = csv.writer(self.fh)
        self.cols = columns
        self.w.writerow(columns)

    def write(self, row: dict) -> None:
        self.w.writerow([_cell(c, row.get(c)) for c in self.cols])

    def close(self) -> None:
        self.fh.close()


def write_json(path: str | Path, payload) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")
    return p


def write_xlsx(path: str | Path, sheets: dict[str, list[dict]]) -> Path:
    """One sheet per table. Needs the optional 'xlsx' extra (openpyxl)."""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
    except ImportError as e:  # pragma: no cover - depends on the environment
        raise RuntimeError("xlsx output needs openpyxl: pip install 'cost-alloc[xlsx]'") from e
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(title=name[:31])
        cols = list(rows[0]) if rows else ["(empty)"]
        ws.append(cols)
        for c in ws[1]:
            c.font = Font(bold=True)
        for r in rows:
            out = []
            for c in cols:
                v = _cell(c, r.get(c))
                if c in NUMERIC_COLS and isinstance(v, str) and _NUMERIC.match(v):
                    v = float(v) if "." in v else int(v)
                out.append(v)
            ws.append(out)
        ws.freeze_panes = "A2"
        for i, c in enumerate(cols, start=1):
            width = max([len(str(c))] + [len(str(r.get(c, ""))) for r in rows[:200]])
            ws.column_dimensions[ws.cell(1, i).column_letter].width = min(60, max(10, width + 2))
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    wb.save(p)
    return p
