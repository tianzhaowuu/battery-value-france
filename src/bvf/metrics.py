"""Shape-aware forecast accuracy metrics (docs/model.md, phase 2).

All metrics compare one day's forecast with that day's actual prices and
ignore the daily price level, which does not affect arbitrage.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd


def shape_mae(forecast: np.ndarray, actual: np.ndarray) -> float:
    """MAE after removing each series' daily mean; 0 for a pure level error."""
    f = np.asarray(forecast, float)
    a = np.asarray(actual, float)
    return float(np.mean(np.abs((f - f.mean()) - (a - a.mean()))))


def rank_correlation(forecast: np.ndarray, actual: np.ndarray) -> float:
    """Spearman correlation within the day (NaN if either series is constant)."""
    f = pd.Series(forecast, dtype=float)
    a = pd.Series(actual, dtype=float)
    if f.nunique() < 2 or a.nunique() < 2:
        return float("nan")
    return float(f.rank().corr(a.rank()))


def periods_to_fill(energy_mwh: float, power_mw: float, dt_hours: float) -> int:
    """k = number of periods needed to charge fully at rated power."""
    return math.ceil(round(energy_mwh / power_mw / dt_hours, 9))


def extreme_hit_rate(forecast: np.ndarray, actual: np.ndarray, k: int) -> float:
    """Share of the k cheapest and k dearest actual periods that the forecast also ranks there.

    Ties are broken by period order (stable sort).
    """
    f = np.asarray(forecast, float)
    a = np.asarray(actual, float)
    if not 0 < k <= len(a) // 2:
        raise ValueError(f"k={k} must be between 1 and half the number of periods ({len(a)})")
    order_f = np.argsort(f, kind="stable")
    order_a = np.argsort(a, kind="stable")
    low = len(set(order_f[:k]) & set(order_a[:k]))
    high = len(set(order_f[-k:]) & set(order_a[-k:]))
    return (low + high) / (2 * k)


def day_metrics(forecast: np.ndarray, actual: np.ndarray, k: int) -> dict[str, float]:
    """All accuracy metrics for one day."""
    f = np.asarray(forecast, float)
    a = np.asarray(actual, float)
    return {"mae": float(np.mean(np.abs(f - a))), "shape_mae": shape_mae(f, a),
            "rank_corr": rank_correlation(f, a), "extreme_hit": extreme_hit_rate(f, a, k)}
