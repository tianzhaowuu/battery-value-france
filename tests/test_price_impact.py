"""Tests for the fleet price-impact model."""

import numpy as np
import pandas as pd
import pytest

from bvf.battery import BatteryParams, optimise_day
from bvf.price_impact import equilibrium_day, estimate_slope

P = BatteryParams()
PRICES = np.array([40, 35, 30, 20, 5, -10, -50, -80, -60, -20, 0, 10,
                   15, 20, 30, 50, 80, 120, 150, 130, 90, 70, 60, 50], dtype=float)


def test_zero_fleet_equals_price_taker_lp() -> None:
    eq = equilibrium_day(PRICES, 1.0, P, 0.005, 0.0)
    lp = optimise_day(PRICES, 1.0, P, binary=False)
    assert eq["revenue_eur_per_mw"] == pytest.approx(lp.objective_eur, abs=1e-6)


def test_revenue_and_spread_fall_with_fleet_size() -> None:
    res = [equilibrium_day(PRICES, 1.0, P, 0.005, n) for n in (0, 1000, 5000, 20000)]
    rev = [r["revenue_eur_per_mw"] for r in res]
    spread = [r["spread_after"] for r in res]
    assert all(a >= b - 1e-6 for a, b in zip(rev, rev[1:]))
    assert all(a >= b - 1e-6 for a, b in zip(spread, spread[1:]))


def test_estimate_slope_recovers_known_value() -> None:
    idx = pd.date_range("2024-01-01", periods=24 * 60, freq="h", tz="UTC")
    rng = np.random.default_rng(0)
    load = 50_000 + 8_000 * np.sin(np.arange(len(idx)) / 24 * 2 * np.pi) + rng.normal(0, 500, len(idx))
    day_level = np.repeat(rng.normal(80, 30, 60), 24)
    price = day_level + 0.004 * load + rng.normal(0, 1, len(idx))
    slope, r2, n = estimate_slope(pd.Series(price, idx), pd.Series(load, idx))
    assert slope == pytest.approx(0.004, rel=0.02)
    assert n == len(idx)
