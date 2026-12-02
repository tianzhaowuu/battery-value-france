"""No-look-ahead tests for forecast features and training."""

import numpy as np
import pandas as pd
import pytest

from bvf.features import FEATURES, build_feature_table
from bvf.timeutils import clean_prices


def _prices(start: str, end: str) -> pd.Series:
    idx = pd.date_range(pd.Timestamp(start, tz="Europe/Paris"), pd.Timestamp(end, tz="Europe/Paris"),
                        freq="h", inclusive="left").tz_convert("UTC")
    rng = np.random.default_rng(0)
    return pd.Series(rng.normal(60, 30, len(idx)), index=idx)


def test_features_of_day_d_ignore_prices_from_d_onward() -> None:
    raw = _prices("2024-03-01", "2024-04-15")
    day = pd.Timestamp("2024-04-01")
    base = build_feature_table(clean_prices(raw))
    perturbed = raw.copy()
    later = perturbed.index.tz_convert("Europe/Paris") >= day.tz_localize("Europe/Paris")
    perturbed[later] += 1000.0
    pert = build_feature_table(clean_prices(perturbed))
    sel = lambda t: t[t["day"] == day][FEATURES]  # noqa: E731
    pd.testing.assert_frame_equal(sel(base), sel(pert))


def test_first_rows_need_seven_days_of_history() -> None:
    table = build_feature_table(clean_prices(_prices("2024-03-01", "2024-03-20")))
    assert table["day"].min() == pd.Timestamp("2024-03-08")


def test_dst_day_has_23_feature_rows() -> None:
    table = build_feature_table(clean_prices(_prices("2024-03-20", "2024-04-05")))
    assert (table["day"] == pd.Timestamp("2024-03-31")).sum() == 23


def test_lgbm_forecasts_for_a_month_ignore_that_month_and_later() -> None:
    from bvf.forecast import lgbm_expanding

    table = build_feature_table(clean_prices(_prices("2024-01-01", "2024-04-30")))
    params = {"n_estimators": 20}
    base = lgbm_expanding(table, "2024-03", params)
    leaked = table.copy()
    leaked.loc[leaked["day"] >= pd.Timestamp("2024-03-01"), "price"] += 1000.0
    pert = lgbm_expanding(leaked, "2024-03", params)
    march = table["day"].dt.month == 3
    idx = table.index[march]
    np.testing.assert_allclose(base.loc[idx].to_numpy(), pert.loc[idx].to_numpy())


def test_load_features_align_by_hour_and_day() -> None:
    from bvf.features import load_features

    # Hourly load forecast in UTC; a 15-min day in Paris time (DST change day 2025-10-26: 25 h).
    load = pd.Series(np.arange(24 * 5, dtype=float),
                     index=pd.date_range("2025-10-24", periods=24 * 5, freq="h", tz="UTC"))
    day = pd.Timestamp("2025-10-26", tz="Europe/Paris")
    idx = pd.date_range(day, day + pd.Timedelta(hours=25), freq="15min", inclusive="left")
    f = load_features(idx, load)
    assert len(f) == 100
    hour_vals = load.reindex(idx.tz_convert("UTC").floor("h"))
    np.testing.assert_array_equal(f["load_fc"].to_numpy(), hour_vals.to_numpy())
    assert (f["load_fc"].to_numpy()[:4] == f["load_fc"].iloc[0]).all()
    assert f["load_fc_max"].iloc[0] == hour_vals.max()
    assert f["load_fc_mean"].iloc[0] == pytest.approx(hour_vals.unique().mean())
