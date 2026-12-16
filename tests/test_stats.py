import pytest

from rlsproof.stats import zero_leak_upper


def test_zero_leak_upper_is_exact():
    assert zero_leak_upper(1) == pytest.approx(0.95)
    assert zero_leak_upper(3000) == pytest.approx(1 - 0.05 ** (1 / 3000))
    assert zero_leak_upper(3000) < 3 / 3000          # tighter than the rule of three


def test_zero_leak_upper_needs_probes():
    with pytest.raises(ValueError):
        zero_leak_upper(0)
