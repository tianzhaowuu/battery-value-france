"""ENTSO-E inputs for phase 3 v2: neighbour prices, cross-border schedules,
offshore wind and pumped storage (docs/model.md, phase 3).

Usage (needs ENTSOE_API_KEY in .env):
    python scripts/prepare_trade_data.py --year 2024
Writes data/processed/trade_<year>.csv (hourly, not committed) and
results/trade_inputs_<year>.csv (per-border summary).
"""

from __future__ import annotations

import argparse
import warnings
from pathlib import Path
from typing import Callable

import pandas as pd

from bvf.data import RAW_DIR, _entsoe_client, load_eco2mix_hourly

ROOT = Path(__file__).resolve().parents[1]
PRICE_ZONES = ("BE", "DE_LU", "CH", "IT_NORD", "ES")  # neighbours with SDAC prices on ENTSO-E
BORDERS = PRICE_ZONES + ("GB",)                       # GB: no price on ENTSO-E, flows kept as observed
TZ = "Europe/Paris"


def monthly(name: str, fetch: Callable[[pd.Timestamp, pd.Timestamp], pd.Series], year: int) -> pd.Series:
    """Fetch a series month by month with a CSV cache in data/raw/entsoe/extra/<name>/."""
    parts = []
    for m in pd.date_range(f"{year}-01-01", f"{year}-12-01", freq="MS"):
        path = RAW_DIR / "entsoe" / "extra" / name / f"{m:%Y-%m}.csv"
        if not path.exists():
            start = pd.Timestamp(m, tz=TZ)
            end = start + pd.offsets.MonthBegin(1)
            s = fetch(start, end)
            s = s[(s.index >= start) & (s.index < end)]
            s.index = s.index.tz_convert("UTC")
            path.parent.mkdir(parents=True, exist_ok=True)
            s.rename(name).to_csv(path, index_label="utc")
        df = pd.read_csv(path)
        parts.append(pd.Series(df.iloc[:, 1].to_numpy(float), index=pd.to_datetime(df["utc"], utc=True)))
    s = pd.concat(parts).sort_index()
    return s[~s.index.duplicated()].resample("h").mean()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--year", type=int, default=2024)
    args = parser.parse_args()
    y = args.year
    warnings.filterwarnings("ignore", category=FutureWarning)
    c = _entsoe_client()
    hours = pd.date_range(pd.Timestamp(f"{y}-01-01", tz=TZ), pd.Timestamp(f"{y + 1}-01-01", tz=TZ),
                          freq="h", inclusive="left").tz_convert("UTC")
    out = pd.DataFrame(index=hours)
    for z in PRICE_ZONES:
        out[f"price_{z}"] = monthly(f"price_{z}", lambda s, e, z=z: c.query_day_ahead_prices(z, start=s, end=e), y)
    for z in BORDERS:
        out[f"exp_{z}"] = monthly(f"exp_FR_{z}", lambda s, e, z=z: c.query_scheduled_exchanges("FR", z, start=s, end=e, dayahead=False), y)
        out[f"imp_{z}"] = monthly(f"imp_{z}_FR", lambda s, e, z=z: c.query_scheduled_exchanges(z, "FR", start=s, end=e, dayahead=False), y)

    def offshore(start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        # entsoe-py fails to concatenate December 2024 (one chunk has two column levels),
        # so query each half of the month separately and keep the generation column.
        mid = start + pd.Timedelta(days=15)
        parts = []
        for a, b in ((start, mid), (mid, end)):
            df = c.query_generation("FR", start=a, end=b, psr_type="B18")
            if isinstance(df.columns, pd.MultiIndex):
                df = df.loc[:, [col for col in df.columns if "Actual Aggregated" in col]]
            parts.append(df.iloc[:, 0])
        s = pd.concat(parts)
        return s[~s.index.duplicated()]

    off = monthly("gen_FR_wind_offshore", offshore, y)
    cap = {}
    for yy in (y, y + 1):
        t = pd.Timestamp(f"{yy}-01-01", tz=TZ)
        cap[yy] = float(c.query_installed_generation_capacity("FR", start=t, end=t + pd.Timedelta(days=1), psr_type="B18").iloc[0, 0])
    frac = (hours - hours[0]) / (hours[-1] - hours[0])
    off_cap = cap[y] + (cap[y + 1] - cap[y]) * frac
    # ENTSO-E has a 20-hour gap on 27-28 December 2024: fill it linearly (counted in the summary)
    off = off.reindex(hours)
    offshore_filled = int(off.isna().sum())
    off = off.interpolate(limit_area="inside")
    out["offshore_mw"] = off
    out["cf_offshore"] = (off / off_cap).clip(0, 1)

    # Pumped storage from eCO2mix: turbine output and pumping (pompage is negative)
    ps = load_eco2mix_hourly(y - 1, y + 1, ("pompage", "hydraulique_step_turbinage"))
    out["ps_pump_mw"] = -ps["pompage"].reindex(hours)
    out["ps_turbine_mw"] = ps["hydraulique_step_turbinage"].reindex(hours)

    missing = out.isna().sum()
    out = out.interpolate(limit=3)
    if out.isna().any().any():
        raise RuntimeError(f"Missing hours after filling: {out.isna().sum()[out.isna().sum() > 0].to_dict()}")
    path = ROOT / "data" / "processed" / f"trade_{y}.csv"
    out.to_csv(path, index_label="time_utc", date_format="%Y-%m-%dT%H:%M:%SZ")

    rows = []
    for z in BORDERS:
        rows.append({"border": z, "max_export_mw": out[f"exp_{z}"].max(), "max_import_mw": out[f"imp_{z}"].max(),
                     "net_export_twh": (out[f"exp_{z}"] - out[f"imp_{z}"]).sum() / 1e6,
                     "mean_price": out[f"price_{z}"].mean() if z in PRICE_ZONES else float("nan"),
                     "hours_filled": int(missing.get(f"exp_{z}", 0))})
    summary = pd.DataFrame(rows)
    extra = pd.DataFrame([
        {"border": "offshore_capacity_start_mw", "max_export_mw": cap[y]},
        {"border": "offshore_capacity_end_mw", "max_export_mw": cap[y + 1]},
        {"border": "offshore_cf_mean", "max_export_mw": out["cf_offshore"].mean()},
        {"border": "offshore_hours_filled", "max_export_mw": offshore_filled},
        {"border": "pumped_storage_turbine_twh", "max_export_mw": out["ps_turbine_mw"].sum() / 1e6},
        {"border": "pumped_storage_pump_twh", "max_export_mw": out["ps_pump_mw"].sum() / 1e6},
        {"border": "pumped_storage_max_turbine_mw", "max_export_mw": out["ps_turbine_mw"].max()},
        {"border": "pumped_storage_max_pump_mw", "max_export_mw": out["ps_pump_mw"].max()},
    ])
    summary = pd.concat([summary, extra], ignore_index=True)
    summary.round(3).to_csv(ROOT / "results" / f"trade_inputs_{y}.csv", index=False)
    print(summary.round(2).to_string(index=False))


if __name__ == "__main__":
    main()
