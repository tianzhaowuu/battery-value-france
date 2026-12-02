"""Phase 2: produce day-ahead price forecasts and their accuracy.

Usage:
    python scripts/run_forecast.py --start 2023-01-01 --end 2026-11-30 --first-month 2024-01
Writes data/processed/forecasts.csv (not committed; regenerate with this script)
and results/forecast_accuracy.csv.

Models: persistence, seasonal naive, LightGBM on prices + calendar (the main,
tradable model) and LightGBM + a load forecast for day D, one model per
source in --load-sources (comma-separated, default "rte_j1,entsoe"):
  rte_j1  RTE eCO2mix J-1 forecast, may include post-gate-closure updates:
          a labelled look-ahead sensitivity (no key needed)
  entsoe  ENTSO-E day-ahead total load forecast (needs ENTSOE_API_KEY in .env)
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from bvf.data import load_eco2mix_hourly, load_energy_charts, load_entsoe
from bvf.features import FEATURES, LOAD_FEATURES, build_feature_table
from bvf.forecast import lgbm_expanding, naive_forecasts
from bvf.timeutils import clean_prices

ROOT = Path(__file__).resolve().parents[1]
LOAD_MODEL = {"rte_j1": "lightgbm_rte_load", "entsoe": "lightgbm_entsoe_load"}


def load_forecast(source: str, start: str, end: str) -> pd.Series:
    """Hourly load forecast for the delivery day (MW), UTC index."""
    if source == "rte_j1":
        s = load_eco2mix_hourly(pd.Timestamp(start).year, pd.Timestamp(end).year + 1,
                                ("prevision_j1",))["prevision_j1"]
    else:
        s = load_entsoe("load_forecast", start, (pd.Timestamp(end) + pd.Timedelta(days=1)).strftime("%Y-%m-%d"))
        s = s[~s.index.duplicated()].resample("h").mean()
    return s.dropna()


def accuracy(fc: pd.DataFrame, models: list[str]) -> pd.DataFrame:
    """MAE and RMSE by year, overall, and in negative-price periods."""
    rows = []
    groups = [("all", fc)] + [(str(y), g) for y, g in fc.groupby(fc["day"].dt.year)]
    groups.append(("negative_price_periods", fc[fc["price"] < 0]))
    for label, g in groups:
        for m in models:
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
    parser.add_argument("--load-sources", default="rte_j1,entsoe")
    args = parser.parse_args()
    sources = [s for s in args.load_sources.split(",") if s]
    unknown = set(sources) - set(LOAD_MODEL)
    if unknown:
        raise SystemExit(f"Unknown load source(s): {sorted(unknown)}")

    prices = clean_prices(load_energy_charts(args.start, args.end))
    table = build_feature_table(prices)
    lgbm = lgbm_expanding(table, args.first_month)
    fc = table.loc[lgbm.index, ["day", "dt", "price"]].join(naive_forecasts(table)).join(lgbm)
    models = ["persistence", "seasonal_naive", "lightgbm"]
    for src in sources:
        t = build_feature_table(prices, load_forecast(src, args.start, args.end))
        missing = t.loc[lgbm.index, "load_fc"].isna().mean()
        print(f"Load forecast ({src}) missing for {100 * missing:.2f}% of test periods")
        name = LOAD_MODEL[src]
        fc = fc.join(lgbm_expanding(t, args.first_month, features=FEATURES + LOAD_FEATURES, name=name))
        models.append(name)

    out = ROOT / "data" / "processed"
    out.mkdir(parents=True, exist_ok=True)
    fc.to_csv(out / "forecasts.csv", index_label="time")
    acc = accuracy(fc, models)
    (ROOT / "results").mkdir(exist_ok=True)
    acc.round(3).to_csv(ROOT / "results" / "forecast_accuracy.csv", index=False)
    print(acc.pivot(index="sample", columns="model", values="mae").round(2).to_string())


if __name__ == "__main__":
    main()
