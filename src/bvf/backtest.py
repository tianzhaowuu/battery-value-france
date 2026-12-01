"""Schedule on the strategy's prices, settle on actual day-ahead prices."""

from __future__ import annotations

import numpy as np
import pandas as pd

from bvf.battery import BatteryParams, settle
from bvf.strategies import check_information_set, schedule
from bvf.timeutils import split_days

STRATEGY_NAMES = ("perfect_foresight", "persistence", "rule_based")
# Perfect foresight is an upper bound and deliberately uses D prices.
EXEMPT_FROM_INFO_CHECK = {"perfect_foresight"}


def run_backtest(prices: pd.Series, params: BatteryParams,
                 strategies: tuple[str, ...] = STRATEGY_NAMES) -> pd.DataFrame:
    """Daily results for each strategy on days where all strategies can run.

    `prices` must be cleaned and in market time (see timeutils.clean_prices).
    Returns one row per (day, strategy).
    """
    rows = []
    complete_days = {d.date() for d, _, _ in split_days(prices)}
    for day, actual, dt in split_days(prices):
        if (day - pd.Timedelta(days=1)).date() not in complete_days:
            continue  # persistence needs a complete D-1
        history = prices[prices.index < actual.index[0]]
        for name in strategies:
            sched, fc = schedule(name, day, actual, history, dt, params)
            info_ok = check_information_set(day, fc)
            if not info_ok and name not in EXEMPT_FROM_INFO_CHECK:
                raise RuntimeError(f"{name} uses data published after gate closure on {day.date()}")
            rows.append(_day_row(day, name, sched, actual.to_numpy(), params, info_ok))
    return pd.DataFrame(rows)


def _day_row(day: pd.Timestamp, name: str, sched, actual: np.ndarray,
             params: BatteryParams, info_ok: bool) -> dict:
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
