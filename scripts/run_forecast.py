"""Phase 2: produce day-ahead price forecasts and their accuracy.

Usage:
    python scripts/run_forecast.py --start 2023-01-01 --end 2026-11-30 --first-month 2024-01
Writes data/processed/forecasts.csv (not committed; regenerate with this script)
and results/forecast_accuracy.csv.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from bvf.data import load_energy_charts
from bvf.features import build_feature_table
from bvf.forecast import lgbm_expanding, naive_forecasts
from bvf.timeutils import clean_prices

ROOT = Path(__file__).resolve().parents[1]
MODELS = ["persistence", "seasonal_naive", "lightgbm"]


def accuracy(fc: pd.DataFrame) -> pd.DataFrame:
    """MAE and RMSE by year, overall, and in negative-price periods."""
    rows = []
    groups = [("all", fc)] + [(str(y), g) for y, g in fc.groupby(fc["day"].dt.year)]
    groups.append(("negative_price_periods", fc[fc["price"] < 0]))
    for label, g in groups:
        for m in MODELS:
            err = g[m] - g["price"]
            rows.append({"sample": label, "model": m, "periods": len(g),
                         "mae": float(err.abs().mean()), "rmse": float(np.sqrt((err ** 2).mean())),
                         "bias": float(err.mean())})
    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2023-01-01")
    parser.add_argument("--end", default="2026-11-30")
    parser.add_argument("--first-month", default="2024-01")
    args = parser.parse_args()

    table = build_feature_table(clean_prices(load_energy_charts(args.start, args.end)))
    lgbm = lgbm_expanding(table, args.first_month)
    fc = table.loc[lgbm.index, ["day", "dt", "price"]].join(naive_forecasts(table)).join(lgbm)

    out = ROOT / "data" / "processed"
    out.mkdir(parents=True, exist_ok=True)
    fc.to_csv(out / "forecasts.csv", index_label="time")
    acc = accuracy(fc)
    (ROOT / "results").mkdir(exist_ok=True)
    acc.round(3).to_csv(ROOT / "results" / "forecast_accuracy.csv", index=False)
    print(acc.pivot(index="sample", columns="model", values="mae").round(2).to_string())


if __name__ == "__main__":
    main()
