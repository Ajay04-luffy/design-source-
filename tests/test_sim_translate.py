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
