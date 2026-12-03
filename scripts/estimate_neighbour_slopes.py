"""How much does each neighbour's price move when France exports one more GW?

Same method as the French slope in phase 1 (scripts/estimate_price_impact.py): the
within-day OLS slope of the day-ahead price on residual load (load forecast minus
wind and solar forecasts), with day fixed effects. A French export of 1 MW lowers
the neighbour's residual load by 1 MW, so the slope is used as the neighbour's
price response in the capacity model (docs/model.md, phase 3 v3).

Usage (needs ENTSOE_API_KEY in .env and the price cache from prepare_trade_data.py):
    python scripts/estimate_neighbour_slopes.py --year 2024
Writes results/neighbour_price_slopes.csv.
"""

from __future__ import annotations

import argparse
import warnings
from pathlib import Path

import pandas as pd

from bvf.data import _entsoe_client, entsoe_monthly
from bvf.price_impact import estimate_slope

RESULTS = Path(__file__).resolve().parents[1] / "results"
ZONES = ("BE", "DE_LU", "CH", "IT_NORD", "ES")


def renewables(c, zone: str):
    """Fetcher for the day-ahead wind + solar forecast (MW); zones without data give zeros."""
    def fetch(start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        try:
            df = c.query_wind_and_solar_forecast(zone, start=start, end=end)
        except Exception as e:  # entsoe-py raises NoMatchingDataError when nothing is published
            if type(e).__name__ != "NoMatchingDataError":
                raise
            return pd.Series(0.0, index=pd.date_range(start, end, freq="h", inclusive="left"))
        return df.sum(axis=1)
    return fetch


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--year", type=int, default=2024)
    args = parser.parse_args()
    y = args.year
    warnings.filterwarnings("ignore", category=FutureWarning)
    c = _entsoe_client()
    rows = []
    for z in ZONES:
        price = entsoe_monthly(f"price_{z}", lambda s, e, z=z: c.query_day_ahead_prices(z, start=s, end=e), y)
        load = entsoe_monthly(f"loadfc_{z}", lambda s, e, z=z: c.query_load_forecast(z, start=s, end=e).iloc[:, 0], y)
        res = entsoe_monthly(f"wsfc_{z}", renewables(c, z), y)
        residual = load - res.reindex(load.index).fillna(0.0)
        slope, r2, n = estimate_slope(price, residual)
        rows.append({"zone": z, "year": y, "slope_eur_per_mwh_per_gw": slope * 1000, "within_r2": r2, "hours": n,
                     "mean_load_gw": load.mean() / 1000, "mean_wind_solar_gw": res.mean() / 1000})
        print(rows[-1])
    out = pd.DataFrame(rows)
    out.round(4).to_csv(RESULTS / "neighbour_price_slopes.csv", index=False)
    print(out.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
