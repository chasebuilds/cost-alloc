import json
from pathlib import Path

import pytest

from cost_alloc.cli import main

ROOT = Path(__file__).resolve().parents[1]


def _inputs(sample):
    return [str(sample["billing"]), "--rules", str(sample["rules"]), "--mapping", str(sample["mapping"]),
            "--drivers", str(sample["drivers"]), "--budgets", str(sample["budgets"])]


def test_generate(tmp_path, capsys):
    assert main(["generate", "--out", str(tmp_path / "g g"), "--days", "50", "--seed", "3"]) == 0
    assert (tmp_path / "g g" / "billing.csv").exists()
    assert "-example" in capsys.readouterr().out


def test_allocate_writes_everything(sample, tmp_path, capsys):
    out = tmp_path / "report dir"
    assert main(["allocate", *_inputs(sample), "--out", str(out), "--explain"]) == 0
    msg = capsys.readouterr().out
    assert "reconciliation OK" in msg
    for name in ["showback.csv", "reconciliation.csv", "shared_flows.csv", "rule_stats.csv", "coverage.csv", "top_untagged.csv",
                 "top_unallocated.csv", "anomalies.csv", "amortization.csv", "report.json", "report.html", "lines_explained.csv"]:
        assert (out / name).exists(), name
    data = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert data["months"] == ["2026-01", "2026-02", "2026-03"]
    try:
        import openpyxl  # noqa: F401

        assert (out / "report.xlsx").exists()
    except ImportError:
        pass
    html = (out / "report.html").read_text(encoding="utf-8")
    assert "<link" not in html and "@import" not in html and "src=\"http" not in html


def test_showback_text_and_json(sample, capsys):
    assert main(["showback", *_inputs(sample), "--month", "2026-02", "--view", "unblended"]) == 0
    out = capsys.readouterr().out
    assert "Showback 2026-02 (unblended)" in out and "residual 0.00" in out
    assert main(["showback", *_inputs(sample), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["month"] == "2026-03" and data["recon"][0]["residual"] == "0.00"
    assert main(["showback", *_inputs(sample), "--month", "2025-01"]) == 2


def test_anomalies(sample, capsys):
    assert main(["anomalies", *_inputs(sample), "--json"]) == 0
    flags = json.loads(capsys.readouterr().out)
    assert {f["kind"] for f in flags} >= {"spike", "new"}


def test_lint_rules(tmp_path, capsys):
    assert main(["lint-rules", str(ROOT / "examples" / "synthetic-rules.toml")]) == 0
    bad = tmp_path / "bad.toml"
    bad.write_text('[[rule]]\ntype = "service"\nservices = ["x"]\npool = "ghost"\n', encoding="utf-8")
    assert main(["lint-rules", str(bad)]) == 1
    assert "undefined pool" in capsys.readouterr().out
    warn = tmp_path / "warn.toml"
    warn.write_text('[[rule]]\ntype = "default"\nteam = "a"\nextra = 1\n', encoding="utf-8")
    assert main(["lint-rules", str(warn)]) == 0
    assert main(["lint-rules", str(warn), "--strict"]) == 1


def test_bad_inputs_exit_2(tmp_path, capsys):
    p = tmp_path / "b.csv"
    p.write_text("day,amount\n2026-01-01,1\n", encoding="utf-8")
    rules = ROOT / "examples" / "tiny" / "rules.toml"
    assert main(["showback", str(p), "--rules", str(rules)]) == 2
    assert "missing required" in capsys.readouterr().err
    assert main(["showback", str(tmp_path / "nope.csv"), "--rules", str(rules)]) == 2


def test_tiny_example(capsys):
    assert main(["showback", str(ROOT / "examples" / "tiny" / "billing.csv"), "--rules", str(ROOT / "examples" / "tiny" / "rules.toml")]) == 0
    out = capsys.readouterr().out
    assert "147.58" in out


@pytest.mark.parametrize("cmd", ["generate", "allocate", "showback", "anomalies", "lint-rules", "eval"])
def test_help(cmd, capsys):
    with pytest.raises(SystemExit) as e:
        main([cmd, "--help"])
    assert e.value.code == 0
