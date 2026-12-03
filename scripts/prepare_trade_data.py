"""ENTSO-E inputs for phase 3 v2: neighbour prices, cross-border schedules,
offshore wind and pumped storage (docs/model.md, phase 3).

Usage (needs ENTSOE_API_KEY in .env):
    python scripts/prepare_trade_data.py --year 2024
Writes data/processed/trade_<year>.csv (hourly, not committed) and
results/trade_inputs_<year>.csv (per-border summary).
"""

from __future__ import annotations

import argparse
import io
import warnings
from pathlib import Path

import pandas as pd
import requests

from entsoe.exceptions import NoMatchingDataError

from bvf.data import RAW_DIR, _entsoe_client, entsoe_monthly as monthly, load_eco2mix_hourly

ROOT = Path(__file__).resolve().parents[1]
PRICE_ZONES = ("BE", "DE_LU", "CH", "IT_NORD", "ES")  # neighbours with SDAC prices on ENTSO-E
BORDERS = PRICE_ZONES + ("GB",)                       # GB: no price on ENTSO-E, flows kept as observed
TZ = "Europe/Paris"


ECB_URL = "https://data-api.ecb.europa.eu/service/data/EXR/A.USD.EUR.SP00.A"


def usd_per_eur(year: int) -> float:
    """Annual average of the ECB euro reference rate (USD per EUR), cached in data/raw/ecb/."""
    path = RAW_DIR / "ecb" / f"usd_per_eur_{year}.csv"
    if not path.exists():
        r = requests.get(ECB_URL, params={"format": "csvdata", "startPeriod": year, "endPeriod": year}, timeout=60)
        r.raise_for_status()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(r.text, encoding="utf-8")
    df = pd.read_csv(path)
    return float(df.loc[df["TIME_PERIOD"] == year, "OBS_VALUE"].iloc[0])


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
            try:
                df = c.query_generation("FR", start=a, end=b, psr_type="B18")
            except NoMatchingDataError:  # nothing published (early 2023): filled below
                continue
            if isinstance(df.columns, pd.MultiIndex):
                df = df.loc[:, [col for col in df.columns if "Actual Aggregated" in col]]
            parts.append(df.iloc[:, 0])
        if not parts:
            return pd.Series(dtype=float, index=pd.DatetimeIndex([], tz="UTC"))
        s = pd.concat(parts)
        return s[~s.index.duplicated()]

    off = monthly("gen_FR_wind_offshore", offshore, y)
    cap = {}
    for yy in (y, y + 1):
        t = pd.Timestamp(f"{yy}-01-01", tz=TZ)
        cap[yy] = float(c.query_installed_generation_capacity("FR", start=t, end=t + pd.Timedelta(days=1), psr_type="B18").iloc[0, 0])
    frac = (hours - hours[0]) / (hours[-1] - hours[0])
    off_cap = cap[y] + (cap[y + 1] - cap[y]) * frac
    # Gaps in ENTSO-E offshore data (counted in the summary): up to a day is filled linearly
    # (e.g. 27-28 December 2024); longer gaps (months before mid-2023) take the national wind
    # capacity factor of the same hour, scaled by the offshore/national ratio of the hours with data.
    off = off.reindex(hours)
    offshore_filled = int(off.isna().sum())
    gap = off.isna()
    run = gap.groupby((~gap).cumsum()).transform("sum")
    off = off.where(~(gap & (run <= 24)), off.interpolate(limit_area="inside"))
    cf_off = off / off_cap
    long_gap = cf_off.isna()
    if long_gap.any():
        sysd = pd.read_csv(ROOT / "data" / "processed" / f"system_{y}.csv", index_col="time_utc")
        cf_wind = pd.Series(sysd["cf_wind"].to_numpy(), index=hours)
        ratio = cf_off[~long_gap].mean() / cf_wind[~long_gap].mean()
        cf_off = cf_off.fillna(cf_wind * ratio)
        print(f"Offshore: {int(long_gap.sum())} hours filled from national wind x {ratio:.2f}")
    out["offshore_mw"] = cf_off * off_cap
    out["cf_offshore"] = cf_off.clip(0, 1)

    # Pumped storage from eCO2mix: turbine output and pumping (pompage is negative)
    ps = load_eco2mix_hourly(y - 1, y, ("pompage", "hydraulique_step_turbinage"))
    out["ps_pump_mw"] = -ps["pompage"].reindex(hours)
    out["ps_turbine_mw"] = ps["hydraulique_step_turbinage"].reindex(hours)

    # Neighbour prices are in EUR/MWh; the capacity model works in USD (NEA/EPRI costs).
    out["usd_per_eur"] = usd_per_eur(y)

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
        {"border": "usd_per_eur", "max_export_mw": out["usd_per_eur"].iloc[0]},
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
