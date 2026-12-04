"""Make README figures from results/backtest_daily.csv.

Usage (after run_backtest.py):
    python scripts/make_figures.py --start 2023-01-01 --end 2026-11-30
Writes results/fig_cumulative_revenue.png, fig_monthly_revenue.png, fig_typical_day.png
and, if phase 2 / phase 3 results exist, fig_accuracy_vs_value.png and
fig_capacity_scenarios.png.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from bvf.battery import BatteryParams, optimise_day
from bvf.data import load_energy_charts
from bvf.plots import (accuracy_vs_value, capacity_robustness, capacity_scenarios, cumulative_revenue,
                       monthly_revenue, typical_day)
from bvf.timeutils import clean_prices, split_days

RESULTS = Path(__file__).resolve().parents[1] / "results"


def pick_example_day(daily: pd.DataFrame) -> pd.Timestamp:
    """Median perfect-foresight day among days with negative-price revenue in 2024."""
    pf = daily[(daily.strategy == "perfect_foresight") & (daily.day.dt.year == 2024)
               & (daily.negative_price_revenue_eur > 0)].sort_values("revenue_eur")
    return pf.iloc[len(pf) // 2]["day"]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2023-01-01")
    parser.add_argument("--end", default="2026-11-30")
    args = parser.parse_args()

    daily = pd.read_csv(RESULTS / "backtest_daily.csv", parse_dates=["day"])
    cumulative_revenue(daily, RESULTS / "fig_cumulative_revenue.png")
    monthly_revenue(daily, RESULTS / "fig_monthly_revenue.png")

    noise_path, value_path = RESULTS / "noise_experiment.csv", RESULTS / "forecast_value.csv"
    if noise_path.exists() and value_path.exists():  # phase 2 results
        accuracy_vs_value(pd.read_csv(noise_path), pd.read_csv(value_path, index_col="strategy"),
                          RESULTS / "fig_accuracy_vs_value.png")

    runs = sorted((RESULTS / "capacity").glob("*.csv"))
    if runs:
        # One file per (case, weather year, slope multiplier) from julia/scripts/run_scenarios.jl
        scen = pd.concat([pd.read_csv(f) for f in runs], ignore_index=True)
        scen.to_csv(RESULTS / "capacity_scenarios.csv", index=False)
        capacity_scenarios(scen, RESULTS / "fig_capacity_scenarios.png")
        capacity_robustness(scen, RESULTS / "fig_capacity_robustness.png")
    reserve_runs = sorted((RESULTS / "reserves").glob("*.csv"))
    if reserve_runs:
        # One file per (requirement, providers) from julia/scripts/run_reserves.jl
        res = pd.concat([pd.read_csv(f) for f in reserve_runs], ignore_index=True)
        res.sort_values(["providers", "reserve_gw"]).to_csv(RESULTS / "reserve_scenarios.csv", index=False)

    day = pick_example_day(daily)
    prices = clean_prices(load_energy_charts(args.start, args.end))
    params = BatteryParams()
    for d, p, dt in split_days(prices):
        if d == day:
            sched = optimise_day(p.to_numpy(), dt, params, binary=True)
            title = f"Example day {d:%Y-%m-%d}: perfect-foresight schedule (MILP)"
            typical_day(p, sched, title, RESULTS / "fig_typical_day.png")
            print(f"Example day: {d:%Y-%m-%d}, revenue {sched.objective_eur:.0f} EUR")
            break


if __name__ == "__main__":
    main()
