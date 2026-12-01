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
