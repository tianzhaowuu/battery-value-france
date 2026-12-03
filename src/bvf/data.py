"""Download and cache prices and load data.

Sources: Energy-Charts (keyless), ENTSO-E Transparency Platform (key in .env),
RTE eCO2mix via ODRE (keyless). Raw responses are cached in data/raw/ and
never committed.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Callable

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


# --- ENTSO-E Transparency Platform (key in .env) -----------------------------

ENTSOE_QUERIES = ("day_ahead_prices", "load_forecast")


def _entsoe_client():
    """Client with the token from .env (ENTSOE_API_KEY). The key is never logged."""
    import os

    from dotenv import load_dotenv
    from entsoe import EntsoePandasClient

    load_dotenv(RAW_DIR.parents[1] / ".env", encoding="utf-8-sig")  # Notepad may add a BOM
    key = os.environ.get("ENTSOE_API_KEY", "").strip()
    if not key:
        raise RuntimeError("ENTSOE_API_KEY is not set; put it in .env (see .env.example)")
    return EntsoePandasClient(api_key=key, retry_count=4, retry_delay=10)


def load_entsoe_month(query: str, month_start: pd.Timestamp, zone: str = "FR",
                      refresh: bool = False) -> pd.Series:
    """One calendar month (Europe/Paris) of an ENTSO-E series, cached as CSV.

    query: "day_ahead_prices" (EUR/MWh, SDAC) or "load_forecast" (day-ahead
    total load forecast, MW). Returns a Series indexed by UTC period start.
    """
    if query not in ENTSOE_QUERIES:
        raise ValueError(f"unknown query {query!r}")
    path = RAW_DIR / "entsoe" / zone / query / f"{month_start:%Y-%m}.csv"
    if refresh or not path.exists():
        start = pd.Timestamp(month_start.strftime("%Y-%m-%d"), tz="Europe/Paris")
        end = start + pd.offsets.MonthBegin(1)
        client = _entsoe_client()
        if query == "day_ahead_prices":
            s = client.query_day_ahead_prices(zone, start=start, end=end)
        else:
            s = client.query_load_forecast(zone, start=start, end=end).iloc[:, 0]
        s = s[(s.index >= start) & (s.index < end)]
        s.index = s.index.tz_convert("UTC")
        path.parent.mkdir(parents=True, exist_ok=True)
        s.rename(query).to_csv(path, index_label="utc")
    df = pd.read_csv(path)
    return pd.Series(df.iloc[:, 1].to_numpy(dtype=float), index=pd.to_datetime(df["utc"], utc=True),
                     name=query)


def load_entsoe(query: str, start: str, end: str, zone: str = "FR") -> pd.Series:
    """`query` from `start` to `end` inclusive (local dates), UTC index."""
    months = pd.date_range(pd.Timestamp(start).replace(day=1), pd.Timestamp(end), freq="MS")
    s = pd.concat([load_entsoe_month(query, m, zone) for m in months]).sort_index()
    local_dates = s.index.tz_convert("Europe/Paris").normalize().tz_localize(None)
    return s[(local_dates >= pd.Timestamp(start)) & (local_dates <= pd.Timestamp(end))]


# --- RTE eCO2mix via ODRE (no key) -------------------------------------------

ODRE_EXPORT = "https://odre.opendatasoft.com/api/explore/v2.1/catalog/datasets/{ds}/exports/csv"
ECO2MIX_FIELDS = ("consommation", "eolien", "solaire")


def _eco2mix_year(year: int, dataset: str, fields: tuple[str, ...] = ECO2MIX_FIELDS,
                  refresh: bool = False) -> pd.DataFrame:
    """One calendar year (UTC) of national eCO2mix data, cached as CSV."""
    sub = "" if fields == ECO2MIX_FIELDS else "_".join(fields)
    path = RAW_DIR / "eco2mix" / dataset / sub / f"{year}.csv"
    if refresh or not path.exists():
        where = f'date_heure>="{year}-01-01T00:00:00+00:00" and date_heure<"{year + 1}-01-01T00:00:00+00:00"'
        params = {"select": ",".join(("date_heure",) + fields), "where": where,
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


def load_eco2mix_hourly(start_year: int, end_year: int,
                        fields: tuple[str, ...] = ECO2MIX_FIELDS) -> pd.DataFrame:
    """Hourly national eCO2mix fields (default: load, wind, solar; MW), UTC index.

    Uses the consolidated dataset and fills later periods from the
    real-time dataset. Blank rows (the source alternates values and blanks)
    and duplicated timestamps are dropped before averaging to hours.
    """
    frames = []
    for ds in ("eco2mix-national-cons-def", "eco2mix-national-tr"):
        for year in range(start_year, end_year + 1):
            df = _eco2mix_year(year, ds, fields)
            if not df.empty:
                frames.append(df.assign(source=ds))
    df = pd.concat(frames, ignore_index=True)
    df["date_heure"] = pd.to_datetime(df["date_heure"], utc=True)
    df = df.dropna(subset=list(fields))
    df = df.drop_duplicates(subset="date_heure", keep="first")  # consolidated rows come first
    hourly = df.set_index("date_heure")[list(fields)].sort_index().resample("h").mean()
    return hourly.dropna()


def entsoe_monthly(name: str, fetch: Callable[[pd.Timestamp, pd.Timestamp], pd.Series], year: int) -> pd.Series:
    """Fetch a series month by month with a CSV cache in data/raw/entsoe/extra/<name>/."""
    parts = []
    for m in pd.date_range(f"{year}-01-01", f"{year}-12-01", freq="MS"):
        path = RAW_DIR / "entsoe" / "extra" / name / f"{m:%Y-%m}.csv"
        if not path.exists():
            start = pd.Timestamp(m, tz="Europe/Paris")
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
