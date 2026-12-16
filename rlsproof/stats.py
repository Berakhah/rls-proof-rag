from collections.abc import Sequence
from math import sqrt

import numpy as np


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for k successes in n trials."""
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def zero_leak_upper(n: int, alpha: float = 0.05) -> float:
    """Upper bound (1 - alpha) on the per-probe leak rate after n valid probes and 0 leaks."""
    if n <= 0:
        raise ValueError("needs at least one valid probe")
    return float(1 - alpha ** (1 / n))


def bootstrap_mean_ci(values: Sequence[float], resamples: int = 10_000, seed: int = 0) -> tuple[float, float]:
    """Percentile 95% CI of the mean, resampling the values with replacement (CLAUDE.md §8)."""
    if len(values) == 0:
        raise ValueError("needs at least one value")
    a = np.asarray(values, dtype=float)
    rng = np.random.default_rng(seed)
    means = a[rng.integers(0, len(a), size=(resamples, len(a)))].mean(axis=1)
    return (float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5)))
