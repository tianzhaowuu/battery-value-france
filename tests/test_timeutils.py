"""Tests for delivery-day splitting, DST and the 15-min switch."""

import pandas as pd
import pytest

from bvf.timeutils import clean_prices, expected_mtu_hours, expected_periods, split_days


@pytest.mark.parametrize(
    ("day", "n"),
    [
        ("2023-03-26", 23),  # spring forward
        ("2023-10-29", 25),  # fall back
        ("2023-06-15", 24),
        ("2025-09-30", 24),  # last hourly day
        ("2025-10-01", 96),  # first 15-min day
        ("2025-10-26", 100),  # fall back, 15-min
        ("2026-03-29", 92),  # spring forward, 15-min
    ],
)
def test_expected_periods(day: str, n: int) -> None:
    assert expected_periods(day) == n


def test_mtu_switch() -> None:
    assert expected_mtu_hours("2025-09-30") == 1.0
    assert expected_mtu_hours("2025-10-01") == 0.25


def _utc_series(start_local: str, end_local: str, freq: str) -> pd.Series:
    idx = pd.date_range(
        pd.Timestamp(start_local, tz="Europe/Paris"),
        pd.Timestamp(end_local, tz="Europe/Paris"),
        freq=freq,
        inclusive="left",
    ).tz_convert("UTC")
    return pd.Series(range(len(idx)), index=idx, dtype=float)


def test_split_days_handles_dst_from_utc() -> None:
    s = clean_prices(_utc_series("2023-03-25", "2023-03-28", "h"))
    days = {d.date().isoformat(): (len(g), dt) for d, g, dt in split_days(s)}
    assert days == {"2023-03-25": (24, 1.0), "2023-03-26": (23, 1.0), "2023-03-27": (24, 1.0)}


def test_split_days_skips_incomplete_day() -> None:
    s = _utc_series("2023-06-01", "2023-06-03", "h")
    s = s.drop(s.index[5])
    days = [d.date().isoformat() for d, _, _ in split_days(clean_prices(s))]
    assert days == ["2023-06-02"]


def test_clean_prices_keeps_negative_and_drops_exact_duplicates() -> None:
    s = _utc_series("2023-06-01", "2023-06-02", "h") - 10.0
    s = pd.concat([s, s.iloc[:2]])
    out = clean_prices(s)
    assert len(out) == 24
    assert (out < 0).any()


def test_clean_prices_rejects_conflicting_duplicates() -> None:
    s = _utc_series("2023-06-01", "2023-06-02", "h")
    bad = pd.Series([999.0], index=s.index[:1])
    with pytest.raises(ValueError):
        clean_prices(pd.concat([s, bad]))
