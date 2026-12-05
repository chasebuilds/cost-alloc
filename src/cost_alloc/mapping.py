"""Column mapping from a provider export to the generic line-item schema, and streaming readers."""

from __future__ import annotations

import csv
import gzip
import io
import json
import sys
import tomllib
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import NamedTuple

from .money import ZERO, MoneyError, parse_cost

CANONICAL = (
    "date", "account", "service", "resource_id", "usage_type", "cost",
    "tags", "charge_type", "commitment_id", "term_months", "list_cost",
)
REQUIRED = ("date", "cost")
CHARGE_KINDS = ("usage", "upfront", "covered", "credit", "tax", "fee")

# Large JSON tag blobs exceed the csv module's 128 KiB default.
csv.field_size_limit(min(sys.maxsize, 2**31 - 1))


class MappingError(ValueError):
    pass


class Item(NamedTuple):
    line_no: int
    date: str  # YYYY-MM-DD
    month: str  # YYYY-MM
    account: str
    service: str
    resource_id: str
    usage_type: str
    cost: Decimal
    tags: dict
    charge_type: str  # one of CHARGE_KINDS
    commitment_id: str
    term_months: int | None
    list_cost: Decimal | None


@dataclass
class Mapping:
    columns: dict[str, str] = field(default_factory=lambda: {c: c for c in CANONICAL})
    tag_prefix: str | None = "tag_"
    tags_format: str = "auto"  # auto | json | kv
    date_format: str | None = None  # None: first 10 chars must be YYYY-MM-DD
    charge_types: dict[str, str] = field(default_factory=dict)  # raw value (lowercased) -> kind
    default_term_months: int = 12
    amortize_by: str = "owner"  # owner | covered
    name: str = "generic"

    @classmethod
    def load(cls, path: str | Path | None) -> Mapping:
        if path is None:
            return cls()
        p = Path(path).expanduser()
        try:
            data = tomllib.loads(p.read_text(encoding="utf-8-sig"))
        except tomllib.TOMLDecodeError as e:
            raise MappingError(f"{p.name}: {e}") from e
        return cls.from_dict(data, name=p.stem)

    @classmethod
    def from_dict(cls, data: dict, name: str = "mapping") -> Mapping:
        cols = dict(data.get("columns", {}))
        unknown = sorted(set(cols) - set(CANONICAL) - {"tag_prefix"})
        if unknown:
            raise MappingError(f"unknown canonical column(s) in [columns]: {', '.join(unknown)}; known: {', '.join(CANONICAL)}")
        prefix = cols.pop("tag_prefix", None)
        columns = {c: c for c in CANONICAL} if data.get("defaults_to_generic", False) else {}
        columns.update({k: str(v) for k, v in cols.items() if v})
        for req in REQUIRED:
            if req not in columns:
                raise MappingError(f"[columns] must map '{req}'")
        tags = data.get("tags", {})
        charge = {}
        for kind, values in data.get("charge_types", {}).items():
            if kind not in CHARGE_KINDS:
                raise MappingError(f"[charge_types] key '{kind}' is not one of {', '.join(CHARGE_KINDS)}")
            for v in [values] if isinstance(values, str) else values:
                charge[str(v).strip().lower()] = kind
        amort = data.get("amortization", {})
        by = amort.get("allocate_by", "owner")
        if by not in ("owner", "covered"):
            raise MappingError("[amortization] allocate_by must be 'owner' or 'covered'")
        fmt = tags.get("format", "auto")
        if fmt not in ("auto", "json", "kv"):
            raise MappingError("[tags] format must be auto, json or kv")
        return cls(
            columns=columns,
            tag_prefix=prefix if prefix is not None else tags.get("prefix"),
            tags_format=fmt,
            date_format=data.get("date", {}).get("format"),
            charge_types=charge,
            default_term_months=int(amort.get("default_term_months", 12)),
            amortize_by=by,
            name=name,
        )


def parse_tags(raw: str, fmt: str = "auto") -> dict:
    """Tags from a JSON object, a bare '"k": "v", ...' list (no braces) or 'k=v;k2=v2'. Keys are lowercased."""
    s = (raw or "").strip()
    if not s:
        return {}
    obj = None
    if fmt in ("auto", "json"):
        for cand in (s, "{" + s + "}"):
            try:
                obj = json.loads(cand)
                break
            except ValueError:
                continue
        if obj is None and fmt == "json":
            raise MappingError(f"tags are not JSON: {s[:60]!r}")
    if isinstance(obj, dict):
        return {str(k).strip().lower(): ("" if v is None else str(v)) for k, v in obj.items()}
    if isinstance(obj, list):  # [{"key": .., "value": ..}] as in some label exports
        out = {}
        for e in obj:
            if isinstance(e, dict) and "key" in e:
                out[str(e["key"]).strip().lower()] = "" if e.get("value") is None else str(e.get("value"))
        return out
    out = {}
    for part in s.replace(",", ";").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            if k.strip():
                out[k.strip().lower()] = v.strip()
    return out


@dataclass
class ReadStats:
    rows: int = 0
    accepted: int = 0
    rejected: int = 0
    errors: list = field(default_factory=list)  # first 50 (line_no, message)

    def reject(self, line_no: int, msg: str) -> None:
        self.rejected += 1
        if len(self.errors) < 50:
            self.errors.append((line_no, msg))


def open_rows(path: str | Path) -> Iterator[dict]:
    """Stream rows from a CSV (optionally gzipped, detected by magic bytes) without loading it."""
    p = Path(path).expanduser()
    with open(p, "rb") as fb:
        gz = fb.read(2) == b"\x1f\x8b"
    raw = gzip.open(p, "rb") if gz else open(p, "rb")
    with raw, io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as fh:
        yield from csv.DictReader(fh)


def _date(raw: str, fmt: str | None) -> str:
    s = (raw or "").strip()
    if fmt:
        return datetime.strptime(s, fmt).strftime("%Y-%m-%d")
    d = s[:10]
    if len(d) != 10 or d[4] != "-" or d[7] != "-" or not (d[:4] + d[5:7] + d[8:]).isdigit():
        raise ValueError(f"date {s!r} is not YYYY-MM-DD (set [date] format in the mapping)")
    datetime.strptime(d, "%Y-%m-%d")
    return d


def iter_items(rows: Iterable[dict], mapping: Mapping, stats: ReadStats | None = None) -> Iterator[Item]:
    """Turn raw rows into Items. Bad rows are counted and skipped, never guessed."""
    stats = stats if stats is not None else ReadStats()
    cols = mapping.columns
    get = {c: cols.get(c) for c in CANONICAL}
    prefix = mapping.tag_prefix
    tag_cols: list[tuple[str, str]] | None = None
    charge = mapping.charge_types
    fmt = mapping.tags_format
    dates: dict[str, str] = {}  # validated date cache, bounded
    for n, row in enumerate(rows, start=2):  # line 1 is the header
        stats.rows += 1
        if tag_cols is None:
            missing = [f"{c} -> '{get[c]}'" for c in REQUIRED if get[c] not in row]
            if missing:
                raise MappingError(f"missing required column(s): {', '.join(missing)}. File has: {', '.join(list(row)[:30])}")
            tag_cols = [(k, k[len(prefix):].lower()) for k in row if prefix and k and k.startswith(prefix)]
        try:
            raw_date = row.get(get["date"]) or ""
            date = dates.get(raw_date)
            if date is None:
                date = _date(raw_date, mapping.date_format)
                if len(dates) > 4096:
                    dates.clear()
                dates[raw_date] = date
            cost = parse_cost(row.get(get["cost"]) or "")
            tags = parse_tags(row.get(get["tags"]) or "", fmt) if get["tags"] else {}
            for src, key in tag_cols:
                v = row.get(src)
                if v:
                    tags[key] = v
            ct_raw = (row.get(get["charge_type"]) or "").strip().lower() if get["charge_type"] else ""
            kind = charge.get(ct_raw) or (ct_raw if ct_raw in CHARGE_KINDS else "usage")
            term_raw = (row.get(get["term_months"]) or "").strip() if get["term_months"] else ""
            lc_raw = (row.get(get["list_cost"]) or "").strip() if get["list_cost"] else ""
            yield Item(
                n, date, date[:7],
                (row.get(get["account"]) or "").strip() if get["account"] else "",
                (row.get(get["service"]) or "").strip() if get["service"] else "",
                (row.get(get["resource_id"]) or "").strip() if get["resource_id"] else "",
                (row.get(get["usage_type"]) or "").strip() if get["usage_type"] else "",
                cost, tags, kind,
                (row.get(get["commitment_id"]) or "").strip() if get["commitment_id"] else "",
                int(term_raw) if term_raw else None,
                parse_cost(lc_raw) if lc_raw else None,
            )
            stats.accepted += 1
        except (ValueError, MoneyError, MappingError) as e:
            if isinstance(e, MappingError) and str(e).startswith("missing required"):
                raise
            stats.reject(n, str(e))


__all__ = ["Item", "Mapping", "MappingError", "ReadStats", "iter_items", "open_rows", "parse_tags", "ZERO"]
