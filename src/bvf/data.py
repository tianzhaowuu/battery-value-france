"""Download and cache day-ahead prices.

Energy-Charts is used as a keyless fallback while the ENTSO-E key is pending.
Raw responses are cached per month in data/raw/ and never committed.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pandas as pd
import requests

ENERGY_CHARTS_URL = "https://api.energy-charts.info/price"
RAW_DIR = Path(__file__).resolve().parents[2] / "data" / "raw"


def _fetch_json(url: str, params: dict[str, str], retries: int = 4, timeout: float = 240.0) -> dict:
    """GET with retries and exponential backoff (the API is sometimes slow)."""
    for attempt in range(retries):
        try:
            r = requests.get(url, params=params, timeout=timeout)
            r.raise_for_status()
            return r.json()
        except (requests.Timeout, requests.ConnectionError, requests.HTTPError):
            if attempt == retries - 1:
                raise
            time.sleep(2 ** (attempt + 2))
    raise AssertionError("unreachable")


def _month_cache_path(zone: str, month_start: pd.Timestamp) -> Path:
    return RAW_DIR / "energy_charts" / zone / f"{month_start:%Y-%m}.json"


def load_energy_charts_month(month_start: pd.Timestamp, zone: str = "FR", refresh: bool = False) -> pd.Series:
    """Prices for one calendar month (Europe/Paris), cached on disk.

    Returns a Series indexed by UTC timestamps (period start), in EUR/MWh.
    """
    path = _month_cache_path(zone, month_start)
    if refresh or not path.exists():
        month_end = month_start + pd.offsets.MonthEnd(0)
        payload = _fetch_json(
            ENERGY_CHARTS_URL,
            {"bzn": zone, "start": f"{month_start:%Y-%m-%d}", "end": f"{month_end:%Y-%m-%d}"},
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload), encoding="utf-8")
    payload = json.loads(path.read_text(encoding="utf-8"))
    idx = pd.to_datetime(payload["unix_seconds"], unit="s", utc=True)
    return pd.Series(payload["price"], index=idx, name="price_eur_mwh", dtype=float)


def load_energy_charts(start: str, end: str, zone: str = "FR") -> pd.Series:
    """Prices from `start` to `end` inclusive (local dates), UTC index."""
    months = pd.date_range(pd.Timestamp(start).replace(day=1), pd.Timestamp(end), freq="MS")
    parts = [load_energy_charts_month(m, zone) for m in months]
    s = pd.concat(parts)
    local_dates = s.index.tz_convert("Europe/Paris").normalize().tz_localize(None)
    return s[(local_dates >= pd.Timestamp(start)) & (local_dates <= pd.Timestamp(end))]


# --- RTE eCO2mix via ODRE (no key) -------------------------------------------

ODRE_EXPORT = "https://odre.opendatasoft.com/api/explore/v2.1/catalog/datasets/{ds}/exports/csv"
ECO2MIX_FIELDS = ("consommation", "eolien", "solaire")


def _eco2mix_year(year: int, dataset: str, refresh: bool = False) -> pd.DataFrame:
    """One calendar year (UTC) of national eCO2mix data, cached as CSV."""
    path = RAW_DIR / "eco2mix" / dataset / f"{year}.csv"
    if refresh or not path.exists():
        where = f'date_heure>="{year}-01-01T00:00:00+00:00" and date_heure<"{year + 1}-01-01T00:00:00+00:00"'
        params = {"select": ",".join(("date_heure",) + ECO2MIX_FIELDS), "where": where,
                  "order_by": "date_heure", "delimiter": ","}
        for attempt in range(4):
            try:
                r = requests.get(ODRE_EXPORT.format(ds=dataset), params=params, timeout=300)
                r.raise_for_status()
                break
            except (requests.Timeout, requests.ConnectionError, requests.HTTPError):
                if attempt == 3:
                    raise
                time.sleep(2 ** (attempt + 2))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(r.content)
    return pd.read_csv(path, encoding="utf-8-sig")


def load_eco2mix_hourly(start_year: int, end_year: int) -> pd.DataFrame:
    """Hourly national load, wind and solar (MW), UTC index.

    Uses the consolidated dataset and fills later periods from the
    real-time dataset. Blank rows (the source alternates values and blanks)
    and duplicated timestamps are dropped before averaging to hours.
    """
    frames = []
    for ds in ("eco2mix-national-cons-def", "eco2mix-national-tr"):
        for year in range(start_year, end_year + 1):
            df = _eco2mix_year(year, ds)
            if not df.empty:
                frames.append(df.assign(source=ds))
    df = pd.concat(frames, ignore_index=True)
    df["date_heure"] = pd.to_datetime(df["date_heure"], utc=True)
    df = df.dropna(subset=list(ECO2MIX_FIELDS))
    df = df.drop_duplicates(subset="date_heure", keep="first")  # consolidated rows come first
    hourly = df.set_index("date_heure")[list(ECO2MIX_FIELDS)].sort_index().resample("h").mean()
    return hourly.dropna()
