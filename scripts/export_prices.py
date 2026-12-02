"""Export cleaned day-ahead prices (complete days only) for the Julia code.

Usage:
    python scripts/export_prices.py --start 2023-01-01 --end 2026-11-30
Writes data/processed/day_ahead_prices.csv (not committed): columns
time_utc, day (Europe/Paris delivery day), dt_hours, price_eur_mwh.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from bvf.data import load_energy_charts
from bvf.timeutils import clean_prices, split_days

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2023-01-01")
    parser.add_argument("--end", default="2026-11-30")
    args = parser.parse_args()
    prices = clean_prices(load_energy_charts(args.start, args.end))
    frames = [pd.DataFrame({"time_utc": p.index.tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ"),
                            "day": f"{day:%Y-%m-%d}", "dt_hours": dt, "price_eur_mwh": p.to_numpy()})
              for day, p, dt in split_days(prices)]
    out = ROOT / "data" / "processed" / "day_ahead_prices.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    df = pd.concat(frames, ignore_index=True)
    df.to_csv(out, index=False)
    print(f"{df['day'].nunique()} days, {len(df)} periods -> {out}")


if __name__ == "__main__":
    main()
