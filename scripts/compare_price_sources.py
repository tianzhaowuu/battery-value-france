"""Cross-check Energy-Charts day-ahead prices against ENTSO-E.

Usage:
    python scripts/compare_price_sources.py --start 2023-01-01 --end 2026-11-30
Writes results/price_source_check.csv (one row per year) and
results/price_source_mismatches.csv (periods that differ by more than 0.01 EUR/MWh
or exist in only one source; periods missing in both are counted in the summary).
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from bvf.data import load_energy_charts, load_entsoe

RESULTS = Path(__file__).resolve().parents[1] / "results"
TOL = 0.01  # EUR/MWh; both sources publish prices with two decimals


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2023-01-01")
    parser.add_argument("--end", default="2026-11-30")
    args = parser.parse_args()

    ec = load_energy_charts(args.start, args.end).rename("energy_charts")
    en = load_entsoe("day_ahead_prices", args.start, args.end).rename("entsoe")
    ec = ec[~ec.index.duplicated()]
    en = en[~en.index.duplicated()]
    both = pd.concat([ec, en], axis=1)
    both["abs_diff"] = (both["energy_charts"] - both["entsoe"]).abs()
    both["year"] = both.index.tz_convert("Europe/Paris").year

    rows = []
    for year, g in both.groupby("year"):
        matched = g.dropna(subset=["energy_charts", "entsoe"])
        rows.append({
            "year": year,
            "periods_entsoe": int(g["entsoe"].notna().sum()),
            "periods_energy_charts": int(g["energy_charts"].notna().sum()),
            "only_entsoe": int((g["entsoe"].notna() & g["energy_charts"].isna()).sum()),
            "only_energy_charts": int((g["energy_charts"].notna() & g["entsoe"].isna()).sum()),
            "missing_in_both": int((g["energy_charts"].isna() & g["entsoe"].isna()).sum()),
            "matched": len(matched),
            "differ_gt_tol": int((matched["abs_diff"] > TOL).sum()),
            "max_abs_diff": round(float(matched["abs_diff"].max()), 4),
        })
    summary = pd.DataFrame(rows)
    summary.to_csv(RESULTS / "price_source_check.csv", index=False)

    one_sided = both["energy_charts"].isna() != both["entsoe"].isna()
    bad = both[(both["abs_diff"] > TOL) | one_sided]
    bad.drop(columns="year").to_csv(RESULTS / "price_source_mismatches.csv", index_label="utc")
    print(summary.to_string(index=False))
    print(f"{len(bad)} mismatched or one-sided periods written to price_source_mismatches.csv")


if __name__ == "__main__":
    main()
