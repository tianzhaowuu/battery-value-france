"""One-at-a-time sensitivity of backtest revenue around the base case.

Varies duration (1/2/4 h at 1 MW), round-trip efficiency (85/90/95%) and
degradation cost (0/2/4/8 EUR/MWh throughput), one parameter at a time.

Usage:
    python scripts/run_sensitivity.py --start 2023-01-01 --end 2025-11-30
Writes results/sensitivity.csv.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import pandas as pd

from bvf.backtest import run_backtest
from bvf.battery import BatteryParams
from bvf.data import load_energy_charts
from bvf.timeutils import clean_prices

RESULTS = Path(__file__).resolve().parents[1] / "results"
BASE = BatteryParams()
VARIATIONS = {
    "duration_h": [("energy_mwh", v) for v in (1.0, 2.0, 4.0)],
    "round_trip_efficiency": [("round_trip_efficiency", v) for v in (0.85, 0.90, 0.95)],
    "degradation_cost_eur_per_mwh": [("degradation_cost_eur_per_mwh", v) for v in (0.0, 2.0, 4.0, 8.0)],
}


def run_case(args: tuple[str, str, float, str, str]) -> pd.DataFrame:
    """Run one backtest case and return yearly totals per strategy."""
    group, field, value, start, end = args
    params = replace(BASE, **{field: value})
    prices = clean_prices(load_energy_charts(start, end))
    daily = run_backtest(prices, params)
    daily["year"] = pd.to_datetime(daily["day"]).dt.year
    g = daily.groupby(["year", "strategy"]).agg(
        days=("revenue_eur", "size"), revenue_eur=("revenue_eur", "sum"), cycles_per_day=("cycles", "mean"))
    g["revenue_eur_per_mw_year"] = g["revenue_eur"] / params.power_mw * 365 / g["days"]
    label = value / params.power_mw if field == "energy_mwh" else value
    return g.reset_index().assign(parameter=group, value=label)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2023-01-01")
    parser.add_argument("--end", default="2025-11-30")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    cases = [(g, f, v, args.start, args.end) for g, vs in VARIATIONS.items() for f, v in vs]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        out = pd.concat(pool.map(run_case, cases), ignore_index=True)

    pf = out[out.strategy == "perfect_foresight"].set_index(["parameter", "value", "year"])["revenue_eur"]
    out["share_of_perfect_foresight_pct"] = 100 * out["revenue_eur"] / pf.reindex(
        pd.MultiIndex.from_frame(out[["parameter", "value", "year"]])).to_numpy()
    cols = ["parameter", "value", "year", "strategy", "days", "revenue_eur_per_mw_year",
            "share_of_perfect_foresight_pct", "cycles_per_day"]
    RESULTS.mkdir(exist_ok=True)
    out[cols].round(2).to_csv(RESULTS / "sensitivity.csv", index=False)

    summary = out.groupby(["parameter", "value", "strategy"])["revenue_eur"].sum().unstack("strategy")
    days = out[out.strategy == "perfect_foresight"].groupby(["parameter", "value"])["days"].sum()
    print((summary.div(days, axis=0) * 365).round(0).to_string())


if __name__ == "__main__":
    main()
