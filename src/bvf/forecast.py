"""Day-ahead price forecasts: naive baselines and LightGBM with monthly retraining."""

from __future__ import annotations

import lightgbm as lgb
import numpy as np
import pandas as pd

from bvf.features import FEATURES

LGBM_PARAMS = {
    "objective": "l1",
    "n_estimators": 600,
    "learning_rate": 0.03,
    "num_leaves": 31,
    "min_child_samples": 50,
    "subsample": 0.8,
    "subsample_freq": 1,
    "colsample_bytree": 0.8,
    "random_state": 0,
    "verbose": -1,
}
CATEGORICAL = ["weekday", "month", "holiday", "is_15min"]


def naive_forecasts(table: pd.DataFrame) -> pd.DataFrame:
    """Persistence (D-1) and seasonal naive (D-7) forecasts."""
    return pd.DataFrame({"persistence": table["lag1"], "seasonal_naive": table["lag7"]}, index=table.index)


def lgbm_expanding(table: pd.DataFrame, first_month: str, params: dict | None = None,
                   features: list[str] | None = None, name: str = "lightgbm") -> pd.Series:
    """LightGBM forecasts, retrained at the start of each month on all earlier days.

    Forecasts for month M use a model trained on days up to the last day of
    M-1, all of which are public before the gate closure of any day in M.
    """
    params = {**LGBM_PARAMS, **(params or {})}
    features = FEATURES if features is None else features
    month = table["day"].dt.to_period("M")
    out = []
    for m in sorted(month[month >= pd.Period(first_month)].unique()):
        train, test = table[month < m], table[month == m]
        model = lgb.LGBMRegressor(**params)
        model.fit(train[features], train["price"], categorical_feature=CATEGORICAL)
        out.append(pd.Series(model.predict(test[features]), index=test.index))
    return pd.concat(out).rename(name)
