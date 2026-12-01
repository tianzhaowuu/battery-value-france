"""Run the phase 1 backtest and write summary tables to results/.

Usage:
    python scripts/run_backtest.py --start 2023-01-01 --end 2025-11-30
Outputs:
    results/backtest_daily.csv      one row per day and strategy
    results/backtest_by_year.csv    revenue, share of perfect foresight, cycles
    results/backtest_by_month.csv   revenue per month and strategy
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from bvf.backtest import run_backtest
from bvf.battery import BatteryParams
from bvf.data import load_energy_charts
from bvf.timeutils import clean_prices

RESULTS = Path(__file__).resolve().parents[1] / "results"


def summarise_by_year(daily: pd.DataFrame, params: BatteryParams) -> pd.DataFrame:
    """Yearly revenue per MW, annualised by the number of days covered."""
    d = daily.assign(year=daily["day"].dt.year)
    g = d.groupby(["year", "strategy"]).agg(
        days=("revenue_eur", "size"),
        revenue_eur=("revenue_eur", "sum"),
        negative_price_revenue_eur=("negative_price_revenue_eur", "sum"),
        cycles_per_day=("cycles", "mean"),
    )
    g["revenue_eur_per_mw_year"] = g["revenue_eur"] / params.power_mw * 365 / g["days"]
    pf = g.xs("perfect_foresight", level="strategy")["revenue_eur"]
    g["share_of_perfect_foresight_pct"] = 100 * g["revenue_eur"] / pf.reindex(g.index.get_level_values("year")).to_numpy()
    g["negative_price_share_pct"] = 100 * g["negative_price_revenue_eur"] / g["revenue_eur"]
    return g


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2023-01-01")
    parser.add_argument("--end", default="2025-11-30")
    args = parser.parse_args()

    params = BatteryParams()
    prices = clean_prices(load_energy_charts(args.start, args.end))
    daily = run_backtest(prices, params)
    daily["day"] = pd.to_datetime(daily["day"])

    RESULTS.mkdir(exist_ok=True)
    daily.round({c: 4 for c in daily.select_dtypes("number").columns}).to_csv(RESULTS / "backtest_daily.csv", index=False)
    by_year = summarise_by_year(daily, params)
    by_year.round(2).to_csv(RESULTS / "backtest_by_year.csv")
    by_month = daily.assign(month=daily["day"].dt.to_period("M")).pivot_table(
        index="month", columns="strategy", values="revenue_eur", aggfunc="sum")
    by_month.round(2).to_csv(RESULTS / "backtest_by_month.csv")

    pd.set_option("display.width", 200)
    print(by_year.round(1).to_string())


if __name__ == "__main__":
    main()
