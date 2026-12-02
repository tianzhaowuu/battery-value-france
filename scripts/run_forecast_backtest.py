"""Phase 2: value of forecasts and of forecast accuracy.

1. Schedule each test day on each forecast (and on actual prices), settle at
   actual prices (base daily MILP, 50% SOC at midnight).
2. Synthetic experiment: forecast = actual + noise, either independent per
   period or one common level error per day, for a grid of noise levels.

Usage (after run_forecast.py):
    python scripts/run_forecast_backtest.py
Writes results/forecast_backtest_by_year.csv, results/forecast_value.csv,
results/noise_experiment.csv.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from bvf.battery import BatteryParams, optimise_day, settle

ROOT = Path(__file__).resolve().parents[1]
FORECASTS = ["persistence", "seasonal_naive", "lightgbm"]
IID_SIGMAS = (2.0, 5.0, 10.0, 15.0, 20.0, 30.0, 45.0, 60.0)
LEVEL_SIGMAS = (10.0, 30.0, 60.0)


def load_days(path: Path) -> list[tuple[pd.Timestamp, pd.DataFrame]]:
    fc = pd.read_csv(path, parse_dates=["day"])
    return list(fc.groupby("day"))


def revenue_row(day: pd.Timestamp, g: pd.DataFrame, name: str, forecast: np.ndarray,
                params: BatteryParams) -> dict:
    """Schedule on `forecast`, settle at actual prices."""
    actual = g["price"].to_numpy()
    dt = float(g["dt"].iloc[0])
    sched = optimise_day(forecast, dt, params, binary=True)
    net = (sched.discharge_mw - sched.charge_mw) * dt
    neg = actual < 0
    return {"day": day, "strategy": name, "revenue_eur": settle(sched, actual, params),
            "negative_price_revenue_eur": float(actual[neg] @ net[neg]),
            "mae": float(np.abs(forecast - actual).mean())}


def backtest_chunk(days: list[tuple[pd.Timestamp, pd.DataFrame]]) -> list[dict]:
    params = BatteryParams()
    rows = []
    for day, g in days:
        rows.append(revenue_row(day, g, "perfect_foresight", g["price"].to_numpy(), params))
        for m in FORECASTS:
            rows.append(revenue_row(day, g, m, g[m].to_numpy(), params))
    return rows


def noise_run(args: tuple[str, float, list[tuple[pd.Timestamp, pd.DataFrame]]]) -> list[dict]:
    kind, sigma, days = args
    params = BatteryParams()
    rng = np.random.default_rng(int(sigma * 100) + (0 if kind == "iid" else 7))
    rows = []
    for day, g in days:
        actual = g["price"].to_numpy()
        eps = rng.normal(0, sigma, len(actual)) if kind == "iid" else np.full(len(actual), rng.normal(0, sigma))
        row = revenue_row(day, g, f"{kind}_{sigma:g}", actual + eps, params)
        rows.append({**row, "noise": kind, "sigma": sigma})
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--forecasts", default=str(ROOT / "data" / "processed" / "forecasts.csv"))
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    days = load_days(Path(args.forecasts))
    results = ROOT / "results"

    chunks = [days[i::args.workers] for i in range(args.workers)]
    noise_jobs = [("iid", s, days) for s in IID_SIGMAS] + [("level", s, days) for s in LEVEL_SIGMAS]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        daily = pd.DataFrame([r for rows in pool.map(backtest_chunk, chunks) for r in rows])
        noise = pd.DataFrame([r for rows in pool.map(noise_run, noise_jobs) for r in rows])

    # 1. Real forecasts, by year
    daily["year"] = daily["day"].dt.year
    by_year = daily.groupby(["year", "strategy"]).agg(
        days=("day", "size"), revenue_eur=("revenue_eur", "sum"),
        negative_price_revenue_eur=("negative_price_revenue_eur", "sum"), day_mae=("mae", "mean"))
    by_year["revenue_eur_per_mw_year"] = by_year["revenue_eur"] * 365 / by_year["days"]
    pf = by_year.xs("perfect_foresight", level="strategy")["revenue_eur"]
    by_year["share_of_perfect_foresight_pct"] = 100 * by_year["revenue_eur"] / pf.reindex(
        by_year.index.get_level_values("year")).to_numpy()
    by_year["negative_price_share_pct"] = 100 * by_year["negative_price_revenue_eur"] / by_year["revenue_eur"]
    by_year.round(2).to_csv(results / "forecast_backtest_by_year.csv")

    # 2. All test days together: revenue, MAE, and value of MAE between forecasts
    total = daily.groupby("strategy").agg(days=("day", "size"), revenue_eur=("revenue_eur", "sum"),
                                          day_mae=("mae", "mean"),
                                          negative_price_revenue_eur=("negative_price_revenue_eur", "sum"))
    total["revenue_eur_per_mw_year"] = total["revenue_eur"] * 365 / total["days"]
    total["share_of_perfect_foresight_pct"] = 100 * total["revenue_eur"] / total.loc["perfect_foresight", "revenue_eur"]
    total["negative_price_share_pct"] = 100 * total["negative_price_revenue_eur"] / total["revenue_eur"]
    p, l = total.loc["persistence"], total.loc["lightgbm"]
    total.loc["lightgbm", "eur_per_mw_year_per_eur_mae_vs_persistence"] = (
        (l["revenue_eur_per_mw_year"] - p["revenue_eur_per_mw_year"]) / (p["day_mae"] - l["day_mae"]))
    total.round(3).to_csv(results / "forecast_value.csv")

    # 3. Noise experiment
    n = noise.groupby(["noise", "sigma"]).agg(days=("day", "size"), revenue_eur=("revenue_eur", "sum"),
                                              day_mae=("mae", "mean")).reset_index()
    n["revenue_eur_per_mw_year"] = n["revenue_eur"] * 365 / n["days"]
    n["share_of_perfect_foresight_pct"] = 100 * n["revenue_eur"] / total.loc["perfect_foresight", "revenue_eur"]
    n.round(3).to_csv(results / "noise_experiment.csv", index=False)

    pd.set_option("display.width", 200)
    print(by_year.round(1).to_string())
    print(total.round(2).to_string())
    print(n.round(2).to_string())


if __name__ == "__main__":
    main()
