from decimal import Decimal
from pathlib import Path

import pytest

from cost_alloc.generate import RULES_TOML
from cost_alloc.mapping import Item
from cost_alloc.rules import RulesError, load_rules

from .conftest import rules_from

ROOT = Path(__file__).resolve().parents[1]


def item(**kw):
    base = dict(line_no=2, date="2026-01-05", month="2026-01", account="100000000001-example", service="Compute", resource_id="i-1",
                usage_type="x", cost=Decimal("1"), tags={}, charge_type="usage", commitment_id="", term_months=None, list_cost=None)
    base.update(kw)
    return Item(**base)


def test_first_match_wins_and_explains(synth_rules):
    t, idx, why = synth_rules.assign(item(tags={"team": "search", "app": "checkout"}))
    assert t == "search" and "tag team=search" in why
    assert synth_rules.rules[idx - 1].name == "team tag"


def test_typo_falls_through_with_a_note(synth_rules):
    t, _, why = synth_rules.assign(item(tags={"team": "paymnts", "app": "ledger"}))
    assert t == "payments"
    assert "not a known team" in why


def test_tag_values_are_case_and_space_insensitive(synth_rules):
    assert synth_rules.assign(item(tags={"team": "  Search "}))[0] == "search"


def test_account_resource_service_and_unallocated(synth_rules):
    assert synth_rules.assign(item(account="100000000003-example"))[0] == "data-platform"
    assert synth_rules.assign(item(service="Kubernetes", resource_id="eks-node-ml-research-123ab"))[0] == "ml-research"
    assert synth_rules.assign(item(service="Kubernetes", resource_id="eks-node-shared-001ab"))[0] == "pool:platform-cluster"
    assert synth_rules.assign(item(service="CDN"))[0] == "mobile"
    t, idx, why = synth_rules.assign(item())
    assert (t, idx, why) == ("unallocated", -1, "no rule matched")


def test_named_group_with_unknown_team_falls_through(synth_rules):
    t, _, why = synth_rules.assign(item(service="Kubernetes", resource_id="eks-node-legacy-001"))
    assert t == "unallocated" and "not a known team" in why


def test_when_filters():
    rs, issues = rules_from("""
[[rule]]
type = "account"
accounts = ["a1"]
team = "x"
when_service = "^Comp"
when_charge_type = ["usage"]
""")
    assert rs, issues
    assert rs.assign(item(account="a1"))[0] == "x"
    assert rs.assign(item(account="a1", service="Storage"))[0] == "unallocated"
    assert rs.assign(item(account="a1", charge_type="credit"))[0] == "unallocated"


@pytest.mark.parametrize("text,needle", [
    ('[[rule]]\ntype = "service"\nservices = ["S"]\npool = "nope"', "undefined pool"),
    ('[[rule]]\ntype = "resource"\npattern = "("\nteam = "a"', "bad regex"),
    ('[[rule]]\ntype = "mystery"', "not one of"),
    ('[[rule]]\ntype = "default"\nteam = "a"\n[[pool]]\nname = "p"\nmethod = "fixed"\nshares = { a = 60, b = 30 }', "sum to 90"),
    ('[[rule]]\ntype = "default"\npool = "a"\n[[pool]]\nname = "a"\ntargets = ["pool:b"]\n[[pool]]\nname = "b"\ntargets = ["pool:a"]', "cycle"),
    ('[settings]\nteams = ["a"]\n[[rule]]\ntype = "default"\nteam = "b"', "not in settings.teams"),
    ('[[rule]]\ntype = "default"\npool = "d"\n[[pool]]\nname = "d"\nmethod = "driver"', "needs driver"),
])
def test_lint_errors(text, needle):
    rs, issues = rules_from(text)
    assert rs is None
    assert any(needle in i.message and i.level == "error" for i in issues), issues


def test_lint_warnings_do_not_block():
    rs, issues = rules_from('[[rule]]\ntype = "default"\nteam = "a"\nteem = 1\n[[rule]]\ntype = "default"\nteam = "b"\n[[pool]]\nname = "idle"')
    assert rs is not None
    msgs = " | ".join(i.message for i in issues)
    assert "unknown key 'teem'" in msgs and "unreachable" in msgs and "no rule or pool sends cost" in msgs


def test_cycle_message_names_the_path():
    _, issues = rules_from('[[rule]]\ntype = "default"\npool = "a"\n'
                           '[[pool]]\nname = "a"\nmethod = "fixed"\nshares = { "pool:b" = 100 }\n'
                           '[[pool]]\nname = "b"\nmethod = "fixed"\nshares = { "pool:c" = 50, x = 50 }\n'
                           '[[pool]]\nname = "c"\nmethod = "even"\ntargets = ["pool:a"]')
    msg = next(i.message for i in issues if "cycle" in i.message)
    assert "pool:a -> pool:b -> pool:c -> pool:a" in msg


def test_pool_order_is_topological(synth_rules):
    order = synth_rules.pool_order
    assert order.index("pool:network") < order.index("pool:platform-cluster")


def test_load_rules_raises(tmp_path):
    p = tmp_path / "r.toml"
    p.write_text("[[rule]]\ntype = 'nope'\n", encoding="utf-8")
    with pytest.raises(RulesError):
        load_rules(p)


def test_examples_match_generator():
    assert (ROOT / "examples" / "synthetic-rules.toml").read_text(encoding="utf-8") == RULES_TOML
    assert load_rules(ROOT / "examples" / "tiny" / "rules.toml").pools["support"].method == "even"
