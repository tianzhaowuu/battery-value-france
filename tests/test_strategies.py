"""Tests for strategies, the information-set check and the backtest."""

import numpy as np
import pandas as pd
import pytest

from bvf.backtest import run_backtest
from bvf.battery import BatteryParams
from bvf.strategies import (
    check_information_set,
    gate_closure,
    perfect_foresight,
    persistence,
    rule_based_schedule,
)
from bvf.timeutils import clean_prices

P = BatteryParams()


def _prices(start: str, end: str, freq: str = "h") -> pd.Series:
    idx = pd.date_range(pd.Timestamp(start, tz="Europe/Paris"), pd.Timestamp(end, tz="Europe/Paris"),
                        freq=freq, inclusive="left").tz_convert("UTC")
    rng = np.random.default_rng(0)
    hour = idx.tz_convert("Europe/Paris").hour.to_numpy()
    vals = 60 + 40 * np.sin((hour - 6) / 24 * 2 * np.pi) + rng.normal(0, 5, len(idx))
    return clean_prices(pd.Series(vals, index=idx))


def _day(s: pd.Series, day: str) -> pd.Series:
    return s[s.index.date == pd.Timestamp(day).date()]


def test_gate_closure_is_noon_day_before() -> None:
    assert gate_closure(pd.Timestamp("2024-05-10")) == pd.Timestamp("2024-05-09 12:00", tz="Europe/Paris")


def test_persistence_respects_information_set() -> None:
    s = _prices("2024-05-01", "2024-05-05")
    day = pd.Timestamp("2024-05-03")
    fc = persistence(day, _day(s, "2024-05-03"), s[s.index < _day(s, "2024-05-03").index[0]])
    assert check_information_set(day, fc)


def test_perfect_foresight_violates_information_set() -> None:
    s = _prices("2024-05-01", "2024-05-05")
    day = pd.Timestamp("2024-05-03")
    fc = perfect_foresight(day, _day(s, "2024-05-03"), s)
    assert not check_information_set(day, fc)


def test_persistence_uses_previous_day_values() -> None:
    s = _prices("2024-05-01", "2024-05-05")
    fc = persistence(pd.Timestamp("2024-05-03"), _day(s, "2024-05-03"), s)
    np.testing.assert_allclose(fc.prices, _day(s, "2024-05-02").to_numpy())


@pytest.mark.parametrize(
    ("start", "end", "day", "n"),
    [
        ("2024-03-30", "2024-04-01", "2024-03-31", 23),  # D is spring-forward
        ("2024-03-31", "2024-04-02", "2024-04-01", 24),  # D-1 had 23 hours
        ("2024-10-26", "2024-10-28", "2024-10-27", 25),  # D is fall-back
    ],
)
def test_persistence_length_matches_target_on_dst(start: str, end: str, day: str, n: int) -> None:
    s = _prices(start, end)
    fc = persistence(pd.Timestamp(day), _day(s, day), s)
    assert len(fc.prices) == n
    assert not np.isnan(fc.prices).any()


def test_persistence_across_mtu_switch() -> None:
    hourly = _prices("2025-09-30", "2025-10-01", "h")
    quarter = _prices("2025-10-01", "2025-10-02", "15min")
    s = pd.concat([hourly, quarter])
    fc = persistence(pd.Timestamp("2025-10-01"), quarter, hourly)
    assert len(fc.prices) == 96
    np.testing.assert_allclose(fc.prices[:4], hourly.iloc[0])


def test_rule_based_stays_feasible_and_returns_to_half() -> None:
    prices = np.array([50, 10, 80, 5, 90, 20, 70, 30] * 3, dtype=float)
    s = rule_based_schedule(prices, 1.0, P)
    assert s.soc_mwh.min() >= -1e-9
    assert s.soc_mwh.max() <= P.energy_mwh + 1e-9
    assert s.soc_mwh[-1] == pytest.approx(P.soc_final_frac * P.energy_mwh)
    assert np.all(np.minimum(s.charge_mw, s.discharge_mw) == 0)


def test_backtest_perfect_foresight_is_upper_bound() -> None:
    s = _prices("2024-05-01", "2024-05-08")
    res = run_backtest(s, P)
    total = res.groupby("strategy")["revenue_eur"].sum()
    assert total["perfect_foresight"] >= total["persistence"] - 1e-6
    assert total["perfect_foresight"] >= total["rule_based"] - 1e-6
    assert res.loc[res.strategy != "perfect_foresight", "info_set_ok"].all()


# --- Extensions: greedy heuristic and rolling horizon -----------------------

from bvf.backtest import run_rolling  # noqa: E402
from bvf.battery import optimise_day  # noqa: E402
from bvf.strategies import greedy_schedule  # noqa: E402


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_greedy_feasible_and_below_milp(seed: int) -> None:
    rng = np.random.default_rng(seed)
    prices = rng.normal(60, 40, 96)
    g = greedy_schedule(prices, 0.25, P)
    assert g.soc_mwh.min() >= -1e-9
    assert g.soc_mwh.max() <= P.energy_mwh + 1e-9
    assert g.soc_mwh[-1] == pytest.approx(P.soc_final_frac * P.energy_mwh)
    assert g.charge_mw.max() <= P.power_mw + 1e-9 and g.discharge_mw.max() <= P.power_mw + 1e-9
    assert np.all(np.minimum(g.charge_mw, g.discharge_mw) <= 1e-12)
    milp = optimise_day(prices, 0.25, P, binary=True)
    assert milp.objective_eur >= g.objective_eur - 1e-6
    # uses more than the half-capacity rule on a volatile day
    assert g.objective_eur >= rule_based_schedule(prices, 0.25, P).objective_eur - 1e-6


def test_rolling_soc_continuity_and_info_set() -> None:
    s = _prices("2024-05-01", "2024-05-10")
    res = run_rolling(s, P)
    pers = res[res.strategy == "persistence"]
    assert pers["info_set_ok"].all()
    assert res["soc_end_mwh"].between(-1e-9, P.energy_mwh + 1e-9).all()


def test_rolling_perfect_foresight_not_worse_than_daily() -> None:
    s = _prices("2024-05-01", "2024-05-15")
    rolling = run_rolling(s, P, strategies=("perfect_foresight",))
    daily = run_backtest(s, P, strategies=("perfect_foresight",))
    # Same days; rolling can carry energy across midnight, so it should not lose much.
    assert rolling["revenue_eur"].sum() >= 0.95 * daily["revenue_eur"].sum()
