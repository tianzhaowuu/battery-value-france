"""Forecast features that respect the day-ahead information set.

Every feature for delivery day D is built only from days D-1 and earlier
(published by D-2 ~13:00) and from the calendar, so it is known before the
gate closure of D (D-1 12:00). See docs/model.md, phase 2.
"""

from __future__ import annotations

import holidays
import numpy as np
import pandas as pd

from bvf.strategies import map_by_clock
from bvf.timeutils import expected_mtu_hours, split_days

LAG_DAYS = (1, 2, 7)
FEATURES = ["lag1", "lag2", "lag7", "d1_mean", "d1_min", "d1_max", "d1_std", "d7_mean",
            "hour", "minute", "weekday", "month", "holiday", "is_15min"]
# Optional load-forecast features for day D (docs/model.md, look-ahead sensitivity).
LOAD_FEATURES = ["load_fc", "load_fc_mean", "load_fc_min", "load_fc_max"]


def day_features(day: pd.Timestamp, target_index: pd.DatetimeIndex,
                 by_date: dict, fr_holidays: holidays.HolidayBase) -> pd.DataFrame | None:
    """Features for the periods of `day`; None if a required past day is missing."""
    src = {k: by_date.get((day - pd.Timedelta(days=k)).date()) for k in LAG_DAYS}
    if any(s is None for s in src.values()):
        return None
    d1, d7 = src[1], src[7]
    return pd.DataFrame({
        "lag1": map_by_clock(d1, target_index),
        "lag2": map_by_clock(src[2], target_index),
        "lag7": map_by_clock(d7, target_index),
        "d1_mean": d1.mean(), "d1_min": d1.min(), "d1_max": d1.max(), "d1_std": d1.std(),
        "d7_mean": d7.mean(),
        "hour": target_index.hour, "minute": target_index.minute,
        "weekday": day.weekday(), "month": day.month,
        "holiday": int(day.date() in fr_holidays),
        "is_15min": int(expected_mtu_hours(day) == 0.25),
    }, index=target_index)


def load_features(target_index: pd.DatetimeIndex, load_hourly: pd.Series) -> pd.DataFrame:
    """Load forecast for the periods of one day (hourly value repeated within the hour).

    `load_hourly` is indexed by hour start (any tz). Missing hours give NaN,
    which LightGBM treats as missing.
    """
    hours = target_index.tz_convert("UTC").floor("h")  # UTC: no ambiguous DST hours
    utc = load_hourly.tz_convert("UTC")
    per_period = utc.reindex(hours).to_numpy()
    day_vals = utc.reindex(hours.unique())
    return pd.DataFrame({"load_fc": per_period, "load_fc_mean": day_vals.mean(),
                         "load_fc_min": day_vals.min(), "load_fc_max": day_vals.max()},
                        index=target_index)


def build_feature_table(prices: pd.Series, load_hourly: pd.Series | None = None) -> pd.DataFrame:
    """Features and target for every complete day that has its lag days.

    `prices` must be cleaned and in market time. Columns: FEATURES, 'day',
    'dt' (period length, hours) and 'price' (the target, actual price).
    If `load_hourly` (a load forecast for the delivery day) is given, the
    LOAD_FEATURES columns are added.
    """
    days = list(split_days(prices))
    by_date = {d.date(): p for d, p, _ in days}
    years = range(prices.index.min().year - 1, prices.index.max().year + 2)
    fr_holidays = holidays.France(years=years)
    frames = []
    for day, actual, dt in days:
        f = day_features(day, actual.index, by_date, fr_holidays)
        if f is not None:
            if load_hourly is not None:
                f = f.join(load_features(actual.index, load_hourly))
            frames.append(f.assign(day=day, dt=dt, price=actual.to_numpy()))
    return pd.concat(frames)
