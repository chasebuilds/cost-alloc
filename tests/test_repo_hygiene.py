from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EM_DASH = chr(0x2014)
SKIP = {".git", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache", "build", "dist", "out"}


def _files():
    for p in ROOT.rglob("*"):
        if (
            p.is_file()
            and not (set(p.relative_to(ROOT).parts) & SKIP)
            and p.suffix in {".py", ".md", ".toml", ".yml", ".html", ".txt", ".csv", ".json", ""}
        ):
            yield p


def test_no_em_dashes_anywhere():
    bad = [str(p.relative_to(ROOT)) for p in _files() if EM_DASH in p.read_text(encoding="utf-8", errors="ignore")]
    assert bad == []


def test_example_accounts_are_marked():
    import re

    for p in (ROOT / "examples").rglob("*"):
        if p.is_file():
            for acct in re.findall(r"\b\d{12}(?:-\w+)?", p.read_text(encoding="utf-8")):
                assert acct.endswith("-example"), (p, acct)
