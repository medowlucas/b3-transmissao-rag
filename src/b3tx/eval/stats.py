"""Bootstrap intervals for per-item metrics (questions), seeded so every run gives the same numbers."""

from __future__ import annotations

import numpy as np

from b3tx.eval.scoring import Summary

N_BOOT = 2000
SEED = 21


def _interval(metric: str, point: float, boot: np.ndarray) -> Summary:
    low, high = np.percentile(boot, [2.5, 97.5])
    return Summary(metric=metric, value=float(point), ci_low=float(low), ci_high=float(high))


def bootstrap_mean(values: list[float], metric: str, n_boot: int = N_BOOT, seed: int = SEED) -> Summary:
    if not values:
        return Summary(metric=metric, value=0.0, ci_low=0.0, ci_high=0.0)
    v = np.asarray(values, dtype=float)
    idx = np.random.default_rng(seed).integers(0, len(v), size=(n_boot, len(v)))
    return _interval(metric, v.mean(), v[idx].mean(axis=1))


def paired_mean_difference(a: dict[str, float], b: dict[str, float], metric: str, n_boot: int = N_BOOT,
                           seed: int = SEED) -> Summary:
    """Mean of b - a over the keys both have, resampling the same keys for both."""
    keys = sorted(a.keys() & b.keys())
    return bootstrap_mean([b[k] - a[k] for k in keys], f"{metric}_difference", n_boot, seed)
