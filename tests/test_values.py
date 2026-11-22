import pytest

from app.rules.values import parse_value


@pytest.mark.parametrize("text,value", [("2.2k", 2200), ("100n 100V", 1e-7), ("10u 25V", 1e-5), ("4R7", 4.7), ("0R025", 0.025),
                                        ("2k2", 2200), ("1M", 1e6), ("22R", 22), ("100k", 1e5), ("10", 10), ("4.7u 100V", 4.7e-6),
                                        ("330u 63V", 3.3e-4), ("SS14", None), ("PTC 500mA", None), ("", None)])
def test_parse_value(text, value):
    got = parse_value(text)
    assert (got is None and value is None) or got == pytest.approx(value)
import pytest
from app.rules.values import parse_value
def test_milliohm(): assert parse_value("2.5mR 1% 2512") == pytest.approx(0.0025)
