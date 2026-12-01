"""Value of 15-minute resolution (docs/model.md, extension C).

For every day from 2025-10-01, schedule on 15-min prices and on hourly
averages (power held constant within each hour); settle both on the actual
15-min prices. Done for perfect foresight and for persistence forecasts.

Usage:
    python scripts/compare_resolution.py --end 2026-11-30
Writes results/resolution_15min_vs_hourly.csv and prints the summary.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from bvf.battery import BatteryParams, DaySchedule, optimise_day, settle
from bvf.data import load_energy_charts
from bvf.strategies import persistence
from bvf.timeutils import MTU_15MIN_START, clean_prices, split_days

RESULTS = Path(__file__).resolve().parents[1] / "results"


def hourly_schedule(prices_q: pd.Series, params: BatteryParams) -> DaySchedule:
    """Optimise on hourly means, then hold each hour's power for its four quarters."""
    hour_key = prices_q.index.tz_convert("UTC").floor("h")
    hourly = prices_q.groupby(hour_key).mean()
    s = optimise_day(hourly.to_numpy(), 1.0, params, binary=True)
    pos = hourly.index.get_indexer(hour_key)
    c, p = s.charge_mw[pos], s.discharge_mw[pos]
    soc = params.soc_initial_frac * params.energy_mwh + np.cumsum(
        (params.eta_charge * c - p / params.eta_discharge) * 0.25)
    return DaySchedule(c, p, soc, 0.25, s.objective_eur)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--end", default="2026-11-30")
    args = parser.parse_args()

    params = BatteryParams()
    start = (MTU_15MIN_START - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    prices = clean_prices(load_energy_charts(start, args.end))
    days = list(split_days(prices))
    complete = {d.date() for d, _, _ in days}
    rows = []
    for day, actual, dt in days:
        if dt != 0.25 or (day - pd.Timedelta(days=1)).date() not in complete:
            continue
        history = prices[prices.index < actual.index[0]]
        forecasts = {
            "perfect_foresight": actual,
            "persistence": pd.Series(persistence(day, actual, history).prices, index=actual.index),
        }
        for name, fc in forecasts.items():
            q = optimise_day(fc.to_numpy(), 0.25, params, binary=True)
            h = hourly_schedule(fc, params)
            rows.append({"day": day, "strategy": name,
                         "revenue_15min_eur": settle(q, actual.to_numpy(), params),
                         "revenue_hourly_eur": settle(h, actual.to_numpy(), params)})
    daily = pd.DataFrame(rows)
    RESULTS.mkdir(exist_ok=True)
    daily.round({c: 4 for c in daily.select_dtypes("number").columns}).to_csv(RESULTS / "resolution_15min_vs_hourly.csv", index=False)

    summary = daily.groupby("strategy").agg(
        days=("day", "size"),
        revenue_15min_eur=("revenue_15min_eur", "sum"),
        revenue_hourly_eur=("revenue_hourly_eur", "sum"),
    )
    summary["gain_eur"] = summary["revenue_15min_eur"] - summary["revenue_hourly_eur"]
    summary["gain_pct"] = 100 * summary["gain_eur"] / summary["revenue_hourly_eur"]
    for col in ("revenue_15min_eur", "revenue_hourly_eur", "gain_eur"):
        summary[col.replace("_eur", "_eur_per_mw_year")] = summary[col] / params.power_mw * 365 / summary["days"]
    summary.round(2).to_csv(RESULTS / "resolution_summary.csv")
    print(summary.round(1).to_string())


if __name__ == "__main__":
    main()
