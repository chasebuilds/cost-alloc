import csv
import json
import re

import pytest

from cost_alloc.export import guard, write_csv, write_xlsx
from cost_alloc.report_html import render_html

EVIL = ['=HYPERLINK("http://example.invalid","x")', "+1+1", "-2+3", "@SUM(A1)", "\tcmd", "\rcmd"]


def test_guard():
    for v in EVIL:
        assert guard(v).startswith("'")
    assert guard("payments") == "payments"


def test_csv_guards_text_but_keeps_numbers(tmp_path):
    rows = [{"team": v, "cost": "-12.50", "resource": "-12.50"} for v in EVIL]
    p = write_csv(tmp_path / "x.csv", rows)
    got = list(csv.DictReader(open(p, encoding="utf-8", newline="")))
    assert all(r["team"].startswith("'") for r in got)
    assert all(r["cost"] == "-12.50" for r in got)  # a numeric column stays a number
    assert all(r["resource"] == "'-12.50" for r in got)  # free text that looks like a formula does not


def test_xlsx_has_no_formulas(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    p = write_xlsx(tmp_path / "x.xlsx", {"t": [{"team": v, "cost": "-1.25"} for v in EVIL]})
    ws = openpyxl.load_workbook(p)["t"]
    for row in ws.iter_rows(min_row=2):
        assert row[0].data_type == "s" and str(row[0].value).startswith("'")
        assert row[1].value == -1.25


def test_html_escapes_untrusted_text():
    bad = '</script><img src=x onerror=alert(1)><!--'
    html = render_html({"title": "<b>t</b>", "x": bad})
    assert "</script><img" not in html
    assert "<title>&lt;b&gt;t&lt;/b&gt;</title>" in html
    data = re.search(r'<script type="application/json" id="data">(.*?)</script>', html, re.S).group(1)
    assert json.loads(data)["x"] == bad
    assert "http://" not in html.replace("http://www.w3.org", "") and "https://" not in html
