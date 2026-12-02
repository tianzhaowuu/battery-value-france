"""Hourly inputs for the phase 3 capacity-expansion model (docs/model.md, phase 3).

Usage:
    python scripts/prepare_system_data.py --year 2024
Writes data/processed/system_<year>.csv (not committed) with, per UTC hour:
demand_mw, cf_wind, cf_solar, nuclear_avail, ror_mw, lake_mw, month, day, and
results/system_inputs_<year>.csv with annual totals for the README.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd
import requests

from bvf.data import RAW_DIR, load_eco2mix_hourly

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ("consommation", "nucleaire", "eolien", "solaire", "hydraulique_fil_eau_eclusee", "hydraulique_lacs")
PARC_URL = "https://odre.opendatasoft.com/api/explore/v2.1/catalog/datasets/parc-prod-par-filiere/records"


def installed_capacity() -> pd.DataFrame:
    """End-of-year installed capacity (MW) by technology, ODRE parc-prod-par-filiere."""
    path = RAW_DIR / "odre" / "parc-prod-par-filiere.json"
    if not path.exists():
        r = requests.get(PARC_URL, params={"limit": 100, "order_by": "annee"}, timeout=120)
        r.raise_for_status()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(r.text, encoding="utf-8")
    rows = json.loads(path.read_text(encoding="utf-8"))["results"]
    df = pd.DataFrame(rows).set_index("annee")
    df.index = df.index.astype(int)
    return df[["parc_nucleaire", "parc_eolien", "parc_solaire", "parc_hydraulique"]].astype(float).sort_index()


def capacity_path(cap: pd.DataFrame, column: str, index: pd.DatetimeIndex, year: int) -> pd.Series:
    """Capacity interpolated linearly in time from end of year-1 to end of year."""
    start, end = cap.loc[year - 1, column], cap.loc[year, column]
    frac = (index - index[0]) / (index[-1] - index[0])
    return pd.Series(start + (end - start) * frac, index=index)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--year", type=int, default=2024)
    args = parser.parse_args()
    y = args.year

    hourly = load_eco2mix_hourly(y - 1, y + 1, FIELDS)
    local_year = hourly.index.tz_convert("Europe/Paris").year
    h = hourly[local_year == y]
    full = pd.date_range(pd.Timestamp(f"{y}-01-01", tz="Europe/Paris"), pd.Timestamp(f"{y + 1}-01-01", tz="Europe/Paris"),
                         freq="h", inclusive="left").tz_convert("UTC")
    missing = full.difference(h.index)
    h = h.reindex(full).interpolate(limit=3)
    if h.isna().any().any():
        raise RuntimeError(f"{int(h.isna().any(axis=1).sum())} hours still missing after filling gaps of <= 3 h")

    cap = installed_capacity()
    wind_cap = capacity_path(cap, "parc_eolien", full, y)
    solar_cap = capacity_path(cap, "parc_solaire", full, y)
    nuc_cap = capacity_path(cap, "parc_nucleaire", full, y)
    nuc_ratio = (h["nucleaire"] / nuc_cap).clip(upper=1.0)
    month = full.tz_convert("Europe/Paris").month
    out = pd.DataFrame({
        "demand_mw": h["consommation"],
        "cf_wind": (h["eolien"] / wind_cap).clip(0, 1),
        "cf_solar": (h["solaire"] / solar_cap).clip(0, 1),
        "nuclear_avail": nuc_ratio.groupby(month).transform("max"),
        "ror_mw": h["hydraulique_fil_eau_eclusee"].clip(lower=0),
        "lake_mw": h["hydraulique_lacs"].clip(lower=0),
    }, index=full)
    out["month"] = month
    out["day"] = full.tz_convert("Europe/Paris").strftime("%Y-%m-%d")  # delivery day (local)

    path = ROOT / "data" / "processed" / f"system_{y}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(path, index_label="time_utc", date_format="%Y-%m-%dT%H:%M:%SZ")

    summary = pd.Series({
        "hours": len(out), "hours_filled": len(missing),
        "demand_twh": out["demand_mw"].sum() / 1e6, "peak_demand_gw": out["demand_mw"].max() / 1e3,
        "cf_wind_mean": out["cf_wind"].mean(), "cf_solar_mean": out["cf_solar"].mean(),
        "nuclear_avail_mean": out["nuclear_avail"].mean(),
        "ror_twh": out["ror_mw"].sum() / 1e6, "lake_twh": out["lake_mw"].sum() / 1e6,
        "lake_max_gw": out["lake_mw"].max() / 1e3,
        "nuclear_capacity_end_year_gw": cap.loc[y, "parc_nucleaire"] / 1e3,
    })
    summary.round(4).to_csv(ROOT / "results" / f"system_inputs_{y}.csv", header=["value"], index_label="item")
    print(summary.round(3).to_string())


if __name__ == "__main__":
    main()
