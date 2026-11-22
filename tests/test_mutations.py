"""Mutation tests: every injected bug is caught by its rule, the clean baseline doesn't FAIL on the mutated subject,
and no mutation causes new FAILs in unrelated rules. Slow (about 6 minutes): pytest -m slow tests/test_mutations.py"""
import pytest

from app import mutate


@pytest.mark.slow
def test_every_mutation_caught_without_false_positives():
    rows = {r["id"]: r for r in mutate.run_all()}
    assert set(rows) == {"1a", "1b", "2", "3", "4", "5", "6"}
    for r in rows.values():
        assert r["caught"] and r["evidence"], r
        assert not r["baseline_fail_on_subject"] and not r["collateral_new_fails"], r
    assert {i for i, r in rows.items() if r["caught"] == "FAIL"} == {"2", "4", "5", "6"}
    assert rows["3"]["caught"] == "NEEDS-REVIEW (would fail)"  # 100k pull-up: the I2C limit is uncited until UM10204 is in docs/
    assert any("U11.49" in e for e in rows["1a"]["evidence"])  # the pin that lost its capacitor
    assert any("extra_footprint" in x and "C78" in x for x in rows["1b"]["extra"])  # DRC parity sees the schematic-only removal
