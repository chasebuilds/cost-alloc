import gzip
from pathlib import Path

import pytest

from cost_alloc.mapping import Mapping, MappingError, ReadStats, iter_items, open_rows, parse_tags

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("raw,want", [
    ('{"Team": "payments", "env": "prod"}', {"team": "payments", "env": "prod"}),
    ('"team": "search", "env": "dev"', {"team": "search", "env": "dev"}),
    ("team=growth;env=prod", {"team": "growth", "env": "prod"}),
    ('[{"key": "team", "value": "mobile"}]', {"team": "mobile"}),
    ("", {}),
])
def test_parse_tags(raw, want):
    assert parse_tags(raw) == want


def test_items_tag_columns_dates_and_rejects():
    rows = [
        {"date": "2026-04-01T00:00:00Z", "cost": "1.50", "tag_Team": "search", "tags": '{"app": "x"}'},
        {"date": "04/01/2026", "cost": "2"},
        {"date": "2026-04-02", "cost": "oops"},
    ]
    stats = ReadStats()
    items = list(iter_items(rows, Mapping(), stats))
    assert len(items) == 1
    assert items[0].tags == {"app": "x", "team": "search"}
    assert items[0].month == "2026-04"
    assert stats.rejected == 2 and stats.errors[0][0] == 3


def test_date_format_and_charge_types():
    m = Mapping.from_dict({"columns": {"date": "D", "cost": "C", "charge_type": "T"}, "date": {"format": "%m/%d/%Y"},
                           "charge_types": {"upfront": ["Purchase"]}})
    items = list(iter_items([{"D": "04/03/2026", "C": "5", "T": "Purchase"}, {"D": "04/03/2026", "C": "5", "T": "Other"}], m))
    assert items[0].date == "2026-04-03" and items[0].charge_type == "upfront"
    assert items[1].charge_type == "usage"


def test_missing_required_column_is_an_error():
    with pytest.raises(MappingError, match="missing required"):
        list(iter_items([{"day": "2026-01-01", "cost": "1"}], Mapping()))


def test_mapping_rejects_unknown_columns():
    with pytest.raises(MappingError):
        Mapping.from_dict({"columns": {"date": "a", "cost": "b", "costs": "c"}})


def test_gzip_detected_by_magic_bytes(tmp_path):
    p = tmp_path / "bill.data"
    with gzip.open(p, "wt", encoding="utf-8", newline="") as fh:
        fh.write("date,cost\n2026-01-01,1.25\n")
    assert [r["cost"] for r in open_rows(p)] == ["1.25"]


def test_utf8_bom_header(tmp_path):
    p = tmp_path / "bill with space.csv"
    p.write_bytes("﻿date,cost\n2026-01-01,2\n".encode())
    assert list(iter_items(open_rows(p), Mapping()))[0].cost == 2


@pytest.mark.parametrize("name", ["aws-cur2.toml", "azure-cost-details.toml", "gcp-billing-flattened.toml"])
def test_example_mappings_load(name):
    m = Mapping.load(ROOT / "examples" / "mappings" / name)
    assert "date" in m.columns and "cost" in m.columns


def test_tag_prefix_from_mapping():
    m = Mapping.from_dict({"columns": {"date": "d", "cost": "c"}, "tags": {"prefix": "user:"}})
    it = list(iter_items([{"d": "2026-01-01", "c": "1", "user:Team": "search", "other": "x"}], m))[0]
    assert it.tags == {"team": "search"}
