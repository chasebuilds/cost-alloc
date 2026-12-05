from cost_alloc.anomaly import Params
from cost_alloc.evaluate import markdown, run


def test_eval_one_seed(tmp_path):
    ev = run([5], 90, tmp_path)
    assert all(r["max_abs_residual"] == 0 and r["exact"] == r["months"] for r in ev.recon)
    assert ev.by_rule_type["account"].correct == ev.by_rule_type["account"].lines
    assert ev.by_tag_status["tagged"].correct == ev.by_tag_status["tagged"].lines
    if "wrong" in ev.by_tag_status:  # a wrong tag is trusted; nothing can catch it
        assert ev.by_tag_status["wrong"].correct == 0
    for kind in ("spike", "ramp", "new"):
        a = ev.anomaly[kind]
        assert a["planted"] > 0 and a["found"] / a["planted"] >= 0.5
    md = markdown(ev, Params())
    assert "| tag |" in md and chr(0x2014) not in md
