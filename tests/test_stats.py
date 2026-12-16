import pytest

from rlsproof.stats import bootstrap_mean_ci, wilson, zero_leak_upper


def test_zero_leak_upper_is_exact():
    assert zero_leak_upper(1) == pytest.approx(0.95)
    assert zero_leak_upper(3000) == pytest.approx(1 - 0.05 ** (1 / 3000))
    assert zero_leak_upper(3000) < 3 / 3000          # tighter than the rule of three


def test_zero_leak_upper_needs_probes():
    with pytest.raises(ValueError):
        zero_leak_upper(0)


def test_bootstrap_constant_has_zero_width():
    lo, hi = bootstrap_mean_ci([0.7] * 50, seed=1)
    assert lo == pytest.approx(0.7) and hi == pytest.approx(0.7)


def test_bootstrap_same_seed_same_ci():
    v = [i / 10 for i in range(11)]
    assert bootstrap_mean_ci(v, seed=3) == bootstrap_mean_ci(v, seed=3)


def test_bootstrap_contains_the_mean():
    v = [0.0, 0.0, 1.0, 1.0, 1.0, 0.5, 0.2, 0.9] * 10
    lo, hi = bootstrap_mean_ci(v, seed=5)
    assert 0.0 <= lo < sum(v) / len(v) < hi <= 1.0


def test_bootstrap_needs_values():
    with pytest.raises(ValueError):
        bootstrap_mean_ci([], seed=1)


def test_wilson_edges():
    lo, hi = wilson(0, 200)
    assert lo == 0.0 and 0.0 < hi < 0.02
    lo, hi = wilson(200, 200)
    assert hi == 1.0 and 0.98 < lo < 1.0
