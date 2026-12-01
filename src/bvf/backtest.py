"""Schedule on the strategy's prices, settle on actual day-ahead prices."""

from __future__ import annotations

import numpy as np
import pandas as pd

from bvf.battery import BatteryParams, DaySchedule, optimise_window, settle
from bvf.strategies import (
    Forecast,
    check_information_set,
    da_publication_time,
    map_by_clock,
    schedule,
)
from bvf.timeutils import split_days

STRATEGY_NAMES = ("perfect_foresight", "persistence", "greedy", "rule_based")
ROLLING_STRATEGIES = ("perfect_foresight", "persistence")
# Perfect foresight is an upper bound and deliberately uses D prices.
EXEMPT_FROM_INFO_CHECK = {"perfect_foresight"}


def run_backtest(prices: pd.Series, params: BatteryParams,
                 strategies: tuple[str, ...] = STRATEGY_NAMES) -> pd.DataFrame:
    """Daily results for each strategy, each day solved independently (50% SOC at midnight).

    `prices` must be cleaned and in market time (see timeutils.clean_prices).
    Only days with a complete D-1 are used, so all strategies share the same days.
    Returns one row per (day, strategy).
    """
    rows = []
    days = list(split_days(prices))
    complete = {d.date() for d, _, _ in days}
    for day, actual, dt in days:
        if (day - pd.Timedelta(days=1)).date() not in complete:
            continue
        history = prices[prices.index < actual.index[0]]
        for name in strategies:
            sched, fc = schedule(name, day, actual, history, dt, params)
            ok = _check(name, day, fc)
            rows.append(day_row(day, name, sched, actual.to_numpy(), params, ok))
    return pd.DataFrame(rows)


def run_rolling(prices: pd.Series, params: BatteryParams,
                strategies: tuple[str, ...] = ROLLING_STRATEGIES) -> pd.DataFrame:
    """Rolling-horizon backtest (docs/model.md, extension A).

    At gate closure of D, optimise D and D+1 with a terminal value of stored
    energy, starting from the SOC planned for the end of D-1; execute D only.
    """
    days = list(split_days(prices))
    by_date = {d.date(): (d, p, dt) for d, p, dt in days}
    rows = []
    for name in strategies:
        e_start = params.soc_initial_frac * params.energy_mwh
        for day, actual, dt in days:
            prev = by_date.get((day - pd.Timedelta(days=1)).date())
            if prev is None:
                e_start = params.soc_initial_frac * params.energy_mwh  # gap: restart at 50%
                continue
            nxt = by_date.get((day + pd.Timedelta(days=1)).date())
            fc = _window_forecast(name, day, actual, nxt, prev)
            ok = _check(name, day, fc)
            dts = np.full(len(actual), dt)
            if nxt is not None:
                dts = np.concatenate([dts, np.full(len(nxt[1]), nxt[2])])
            sched = optimise_window(fc.prices, dts, len(actual), e_start, params, binary=True)
            e_start = float(sched.soc_mwh[-1])
            row = day_row(day, name, sched, actual.to_numpy(), params, ok)
            row["soc_end_mwh"] = e_start
            rows.append(row)
    return pd.DataFrame(rows)


def _window_forecast(name: str, day: pd.Timestamp, actual: pd.Series,
                     nxt: tuple | None, prev: tuple) -> Forecast:
    """Prices for the window D (+ D+1 if available) under a strategy."""
    parts = [actual] if nxt is None else [actual, nxt[1]]
    if name == "perfect_foresight":
        pub = [da_publication_time(day)] + ([] if nxt is None else [da_publication_time(nxt[0])])
        return Forecast(np.concatenate([p.to_numpy() for p in parts]), pub)
    if name == "persistence":
        src = prev[1]
        values = np.concatenate([map_by_clock(src, p.index) for p in parts])
        return Forecast(values, [da_publication_time(prev[0])])
    raise ValueError(f"No rolling version of strategy {name}")


def _check(name: str, day: pd.Timestamp, fc: Forecast) -> bool:
    """Information-set check; raises for non-exempt strategies, returns the result."""
    ok = check_information_set(day, fc)
    if not ok and name not in EXEMPT_FROM_INFO_CHECK:
        raise RuntimeError(f"{name} uses data published after gate closure on {day.date()}")
    return ok


def day_row(day: pd.Timestamp, name: str, sched: DaySchedule, actual: np.ndarray,
            params: BatteryParams, info_ok: bool) -> dict:
    """Settled results of one executed day."""
    net = (sched.discharge_mw - sched.charge_mw) * sched.dt_hours
    negative = actual < 0
    return {
        "day": day,
        "strategy": name,
        "revenue_eur": settle(sched, actual, params),
        "negative_price_revenue_eur": float(np.sum(actual[negative] * net[negative])),
        "discharged_mwh": float(np.sum(sched.discharge_mw) * sched.dt_hours),
        "cycles": float(np.sum(sched.discharge_mw) * sched.dt_hours / params.energy_mwh),
        "info_set_ok": info_ok,
    }
