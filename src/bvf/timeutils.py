"""Time-zone and market-time-unit helpers.

Delivery days are defined in Europe/Paris local time. A day has 23, 24 or 25
hours (DST), and the period length changed from 60 to 15 minutes on delivery
day 2025-10-01 (see docs/assumptions.md).
"""

from __future__ import annotations

from collections.abc import Iterator

import pandas as pd

MARKET_TZ = "Europe/Paris"
MTU_15MIN_START = pd.Timestamp("2025-10-01", tz=MARKET_TZ)


def to_market_time(index: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Convert a tz-aware index (typically UTC) to Europe/Paris."""
    if index.tz is None:
        raise ValueError("Timestamps must be timezone-aware (e.g. UTC).")
    return index.tz_convert(MARKET_TZ)


def expected_mtu_hours(delivery_day: pd.Timestamp | str) -> float:
    """Return the official market time unit (hours) for a delivery day."""
    day = pd.Timestamp(delivery_day)
    day = day.tz_localize(MARKET_TZ) if day.tzinfo is None else day.tz_convert(MARKET_TZ)
    return 0.25 if day.normalize() >= MTU_15MIN_START else 1.0


def hours_in_day(delivery_day: pd.Timestamp | str) -> int:
    """Number of clock hours in a Europe/Paris delivery day (23, 24 or 25)."""
    start = pd.Timestamp(delivery_day).tz_localize(MARKET_TZ)
    end = (pd.Timestamp(delivery_day) + pd.Timedelta(days=1)).tz_localize(MARKET_TZ)
    return int((end - start) / pd.Timedelta(hours=1))


def expected_periods(delivery_day: pd.Timestamp | str) -> int:
    """Number of market time units in a delivery day."""
    return round(hours_in_day(delivery_day) / expected_mtu_hours(delivery_day))


def clean_prices(prices: pd.Series) -> pd.Series:
    """Sort, drop exact duplicate timestamps and convert to market time.

    Negative prices are kept: they are real market outcomes, not errors.
    Duplicate timestamps with conflicting values raise an error.
    """
    s = prices.sort_index()
    dup = s.index.duplicated(keep=False)
    if dup.any():
        conflicts = s[dup].groupby(level=0).nunique()
        if (conflicts > 1).any():
            raise ValueError(f"Conflicting duplicate timestamps: {list(conflicts[conflicts > 1].index)}")
        s = s[~s.index.duplicated(keep="first")]
    s.index = to_market_time(s.index)
    return s.astype(float)


def split_days(prices: pd.Series) -> Iterator[tuple[pd.Timestamp, pd.Series, float]]:
    """Yield (delivery_day, prices_of_day, dt_hours) for each complete day.

    Days whose number of periods does not match the expected count (missing
    data) are skipped, so a gap never silently shortens an optimisation.
    """
    if prices.index.tz is None or str(prices.index.tz) != MARKET_TZ:
        raise ValueError(f"Index must be in {MARKET_TZ}; call clean_prices first.")
    for day, group in prices.groupby(prices.index.date):
        if group.isna().any() or len(group) != expected_periods(day):
            continue
        yield pd.Timestamp(day), group, expected_mtu_hours(day)
