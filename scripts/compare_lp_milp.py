"""Compare LP and MILP perfect-foresight revenue and count simultaneous charge/discharge.

Usage:
    python scripts/compare_lp_milp.py --start 2023-01-01 --end 2025-11-30
Writes results/lp_vs_milp_by_year.csv.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from bvf.battery import BatteryParams, optimise_day
from bvf.data import load_energy_charts
from bvf.timeutils import clean_prices, split_days

RESULTS = Path(__file__).resolve().parents[1] / "results"
EPS = 1e-6


def compare_day(prices: pd.Series, dt: float, params: BatteryParams) -> dict[str, float]:
    """Solve LP and MILP for one day and summarise the difference."""
    lp = optimise_day(prices.to_numpy(), dt, params, binary=False)
    milp = optimise_day(prices.to_numpy(), dt, params, binary=True)
    both = np.minimum(lp.charge_mw, lp.discharge_mw) > EPS
    return {
        "lp_eur": lp.objective_eur,
        "milp_eur": milp.objective_eur,
        "has_negative_price": bool((prices < 0).any()),
        "simultaneous_periods": int(both.sum()),
        "simultaneous_at_negative_price": int((both & (prices.to_numpy() < 0)).sum()),
        "burned_mwh": float(np.sum(np.minimum(lp.charge_mw, lp.discharge_mw)) * dt),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2023-01-01")
    parser.add_argument("--end", default="2025-11-30")
    args = parser.parse_args()

    prices = clean_prices(load_energy_charts(args.start, args.end))
    tables = []
    for deg in (0.0, BatteryParams().degradation_cost_eur_per_mwh):
        params = BatteryParams(degradation_cost_eur_per_mwh=deg)
        rows = [{"day": day, **compare_day(p, dt, params)} for day, p, dt in split_days(prices)]
        tables.append(summarise(pd.DataFrame(rows).set_index("day")).assign(degradation_cost_eur_per_mwh=deg))
    out = pd.concat(tables).reset_index().set_index(["degradation_cost_eur_per_mwh", "year"])

    RESULTS.mkdir(exist_ok=True)
    out.round(2).to_csv(RESULTS / "lp_vs_milp_by_year.csv")
    print(out.round(2).to_string())


def summarise(daily: pd.DataFrame) -> pd.DataFrame:
    """Aggregate the daily LP/MILP comparison by year."""
    daily = daily.assign(year=daily.index.year)
    by_year = daily.groupby("year").agg(
        days=("lp_eur", "size"),
        days_with_negative_prices=("has_negative_price", "sum"),
        lp_eur=("lp_eur", "sum"),
        milp_eur=("milp_eur", "sum"),
        days_with_simultaneous=("simultaneous_periods", lambda x: int((x > 0).sum())),
        simultaneous_periods=("simultaneous_periods", "sum"),
        simultaneous_at_negative_price=("simultaneous_at_negative_price", "sum"),
        burned_mwh=("burned_mwh", "sum"),
    )
    by_year["lp_overstatement_eur"] = by_year["lp_eur"] - by_year["milp_eur"]
    by_year["lp_overstatement_pct"] = 100 * by_year["lp_overstatement_eur"] / by_year["milp_eur"]
    return by_year


if __name__ == "__main__":
    main()
