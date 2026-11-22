"""Syntax-only translation of vendor models: every number unchanged, only TABLE statements rewritten, and the
deciding-model rule (translated vendor model if validated, else the behavioral estimate)."""
import collections
import os

import pytest

from app.sim import models, runner, translate, validate

SNIPPET = """.subckt X A B C
R1 A B 1k
G_U1_G14         0 GATE TABLE { V(U1_A2B, U1_ID) }
+ (
+  (-27.19,2.2e-5)(-3.773,-0.1686)(1m,2.2e-5)
+
+  )
E_E1 C 0 TABLE {V(A)} = (0,0) (1,1) (2,4)
.ends
"""


def test_translation_keeps_every_number_and_only_rewrites_tables():
    out, changes = translate.translate_text(SNIPPET)
    assert len(changes) == 2 and "TABLE" not in out
    assert "BG_U1_G14 0 GATE I = pwl(max(min(V(U1_A2B, U1_ID), 1m), -27.19), -27.19, 2.2e-5, -3.773, -0.1686, 1m, 2.2e-5)" in out
    assert "BE_E1 C 0 V = pwl(max(min(V(A), 2), 0), 0, 0, 1, 1, 2, 4)" in out
    assert set(translate.numbers(out)) == set(translate.numbers(SNIPPET))
    assert "R1 A B 1k" in out  # untouched statements stay byte-identical


def test_translated_table_matches_pspice_semantics():
    """PSpice TABLE = piecewise linear, clamped: the translated source gives +22 uA at +9 mV; ngspice's own TABLE doesn't."""
    out, _ = translate.translate_text("G1 0 g TABLE { V(a, b) } ( (-27.19,2.2e-5)(-3.773,-0.1686)(1m,2.2e-5) )\n")
    net = "* t\nVA a 0 0.009\nVB b 0 0\n" + out + "R1 g 0 1k\n.op\n.control\nrun\nlet ig = v(g)/1k\nprint ig\n.endc\n.end\n"
    assert runner.run(net, ngbehavior="psa")["meas"]["ig"] == pytest.approx(2.2e-5, rel=1e-6)


def test_unsorted_table_is_refused():
    with pytest.raises(ValueError, match="ascending"):
        translate.translate_text("G1 0 g TABLE {V(a)} = (1,0) (0,1)\n")


def test_real_tps2493_translation_numbers_identical():
    src = os.path.join(models.DATA_DIR, "models", "TPS2493", "model.lib")
    dst = os.path.join(models.DATA_DIR, "models", "TPS2493", "model_translated.lib")
    if not (os.path.exists(src) and os.path.exists(dst)):
        pytest.skip("TPS2493 not fetched/translated (scripts/fetch-models.sh on the host)")
    a, b = open(src, encoding="latin-1").read(), open(dst, encoding="latin-1").read()
    assert set(translate.numbers(a)) == set(translate.numbers(b))  # every numeric value identical
    extra = collections.Counter(translate.numbers(b)) - collections.Counter(translate.numbers(a))
    _, changes = translate.translate_text(a)
    pairs = [translate.PAIR.findall(translate.HEAD.match(orig).group(6)) for orig, _ in changes]  # the table after the {expr}
    ends = collections.Counter(t for p in pairs for t in (p[0][0], p[-1][0]))
    assert extra == ends  # the only added tokens are each table's own end points, reused for the clamp
    kept = [l for l in a.split("\n") if "TABLE" not in l and not l.lstrip().startswith("+")]
    assert all(l in b.split("\n") for l in kept)


@pytest.mark.parametrize("mid", ["TPS2493_BEH", "TPS2493_TR"])
def test_hot_swap_models_reproduce_three_cited_figures(ingested, mid):
    from app.core.db import session
    from app.core.models import ToolRun
    text, why = models.model_text(mid)
    if text is None:
        pytest.skip(why)
    for rid in validate.validate(mid, user="test-sim"):
        with session() as s:
            sm = s.get(ToolRun, rid).summary
        lo, hi = sm["accept"]
        assert sm["ok"] and lo <= sm["measured"] <= hi, (sm["figure_id"], sm.get("measured"))


def test_deciding_model_is_the_validated_translation_else_behavioral(ingested, monkeypatch):
    from app.core.db import session
    assert models.candidates("TPS2493PWR") == ["TPS2493_TR", "TPS2493_BEH"]  # the untranslated file is never a candidate
    validate.validate("TPS2493_BEH", user="test-sim")
    with session() as s:
        if models.validation(s, "TPS2493_TR"):
            assert models.for_part("TPS2493PWR", s) == "TPS2493_TR"
        monkeypatch.setattr(models, "validation", lambda s, mid: None if mid == "TPS2493_TR" else [object()])
        assert models.for_part("TPS2493PWR", s) == "TPS2493_BEH"


def test_behavioral_hot_swap_into_a_short_faults_after_ct_x_4v_over_27ua():
    """Board circuit around U2 into a 1 ohm short: once the power limit regulates, the timer faults after
    10 nF x 4 V / 27 uA = 1.48 ms (PWR-08). Regression for the timer start condition (22 Nov 2026)."""
    from app.core.db import DESIGN_SOURCE
    from app.ingest.model import build_model
    from app.sim import measure, netlist
    m = build_model(DESIGN_SOURCE)
    caps = sorted({p["ref"] for p in m.pins_on("+24V") if p["ref"].startswith("C") and {q["net"] for q in m.pins_of(p["ref"])} == {"+24V", "GND"}})
    refs = ["U2", "Q3", "D1", "R1", "R2", "R3", "C5", "R4", "R5", "R6", "C6", "C7", "R7", "R8", "C8", "R9"] + caps
    b = {"VIN_P": "V PWL(0 0 1m 24)", "+24V": "R 1", "FLT_VIN": "open", "IMON_VIN": "open", "HSI_DIV": "V PWL(0 0 1m 23.5)"}
    x = netlist.extract(m, refs, b, overrides={"U2": "TPS2493_BEH"})
    r = runner.run("* t\n" + x["netlist"] + runner.control("tran 5u 40m", ["v(xu2.lim)", "v(N_VIN_P)-v(N_VIN_S)", "v(N_HSI_TMR)"]), files=x["files"])
    t, lim, vcs, tmr = r["vectors"]["x"], r["vectors"]["1"], r["vectors"]["2"], r["vectors"]["3"]
    start = next(t[k] for k in range(len(t)) if vcs[k] > lim[k] - 1e-3 and vcs[k] > 1e-3)
    assert measure.crossing(t, tmr, 3.9) - start == pytest.approx(10e-9 * 3.9 / 27e-6, rel=0.1)


def test_reduced_bench_partial_crosscheck_agrees_within_15_percent(ingested):
    from app.core.db import session
    from app.core.models import ToolRun
    from app.sim import hotswap
    if models.model_text("TPS2493_TR")[0] is None:
        pytest.skip("vendor TPS2493 not fetched/translated")
    rid = hotswap.reduced_crosscheck("short", ["p_fet_peak"], user="test-sim")
    with session() as s:
        sm = s.get(ToolRun, rid).summary
    assert sm["status"].startswith("partial cross-check") and "supporting evidence only" in sm["status"]
    assert sm["comparison"]["p_fet_peak"]["agree"] and sm["deciding_model"] == "TPS2493_BEH"


def test_run_plot_endpoint_needs_login_and_a_clean_name(ingested):
    from fastapi.testclient import TestClient
    from app import auth
    from app.api import app
    from app.core.db import session
    with session() as s:
        auth.set_password(s, "prof", "a long enough password")
    with TestClient(app, base_url="https://testserver") as c:
        assert c.get("/api/runs/sim-20261122-183247-fb82/plot/fet_power.png").status_code == 401
        c.post("/api/login", json={"name": "prof", "password": "a long enough password"}, headers={"cf-connecting-ip": "192.0.2.70"})
        for bad in ("/api/runs/..%2F..%2Fetc/plot/x.png", "/api/runs/sim-20261122-183247-fb82/plot/..%2Fvectors.json",
                    "/api/runs/sim-20261122-183247-fb82/plot/vectors.json"):
            assert c.get(bad).status_code == 404, bad
