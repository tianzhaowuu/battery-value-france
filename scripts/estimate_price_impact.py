"""How much would a battery fleet compress the spreads it trades on?

1. Estimate the intraday slope of the French day-ahead price with respect
   to residual load (load - wind - solar, RTE eCO2mix), with day fixed effects.
2. For several fleet sizes, solve the competitive equilibrium of a fleet of
   identical 1 MW / 2 MWh batteries under perfect foresight (docs/model.md,
   extension D) and compare revenue per MW with the price-taker result.

Usage:
    python scripts/estimate_price_impact.py --start 2023-01-01 --end 2026-11-30
Writes results/price_impact_slope.csv and results/price_impact_fleet.csv.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

from bvf.battery import BatteryParams
from bvf.data import load_eco2mix_hourly, load_energy_charts
from bvf.price_impact import equilibrium_day, estimate_slope
from bvf.timeutils import clean_prices, split_days

RESULTS = Path(__file__).resolve().parents[1] / "results"
# 1.6 GW: battery capacity in service in France on 2025-12-31 (RTE, see docs/assumptions.md).
FLEETS_MW = (0, 500, 1600, 5000, 10000)


def slopes(prices: pd.Series, eco: pd.DataFrame) -> pd.DataFrame:
    """Within-day slope of price on residual load, full sample and by year."""
    hourly_price = prices.groupby(prices.index.tz_convert("UTC").floor("h")).mean()
    residual = eco["consommation"] - eco["eolien"] - eco["solaire"]
    rows = []
    local_year = hourly_price.index.tz_convert("Europe/Paris").year
    for label in ["all"] + [str(y) for y in sorted(set(local_year))]:
        p = hourly_price if label == "all" else hourly_price[local_year == int(label)]
        slope, r2, n = estimate_slope(p, residual)
        rows.append({"sample": label, "slope_eur_per_mwh_per_gw": slope * 1000, "within_r2": r2, "hours": n})
    return pd.DataFrame(rows).set_index("sample")


def run_fleet(args: tuple[float, float, list[tuple[pd.Timestamp, list[float], float]]]) -> list[dict]:
    """Equilibrium results for one fleet size over all days."""
    beta, fleet, days = args
    params = BatteryParams()
    return [{"day": d, "fleet_mw": fleet, **equilibrium_day(p, dt, params, beta, fleet)} for d, p, dt in days]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2023-01-01")
    parser.add_argument("--end", default="2026-11-30")
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()

    prices = clean_prices(load_energy_charts(args.start, args.end))
    eco = load_eco2mix_hourly(pd.Timestamp(args.start).year, pd.Timestamp(args.end).year)
    slope_table = slopes(prices, eco)
    RESULTS.mkdir(exist_ok=True)
    slope_table.round(4).to_csv(RESULTS / "price_impact_slope.csv")
    print(slope_table.round(3).to_string())

    beta = slope_table.loc["all", "slope_eur_per_mwh_per_gw"] / 1000  # EUR/MWh per MW
    days = [(d, p.to_list(), dt) for d, p, dt in split_days(prices)]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        out = pd.DataFrame([r for rows in pool.map(run_fleet, [(beta, f, days) for f in FLEETS_MW]) for r in rows])

    out["year"] = pd.to_datetime(out["day"]).dt.year
    g = out.groupby(["year", "fleet_mw"]).agg(
        days=("day", "size"),
        revenue_eur=("revenue_eur_per_mw", "sum"),
        spread_before=("spread_before", "mean"),
        spread_after=("spread_after", "mean"),
    )
    g["revenue_eur_per_mw_year"] = g["revenue_eur"] * 365 / g["days"]
    base = g.xs(0, level="fleet_mw")["revenue_eur"]
    g["share_of_price_taker_pct"] = 100 * g["revenue_eur"] / base.reindex(g.index.get_level_values("year")).to_numpy()
    g["spread_compression_pct"] = 100 * (1 - g["spread_after"] / g["spread_before"])
    g.round(2).to_csv(RESULTS / "price_impact_fleet.csv")
    pd.set_option("display.width", 200)
    print(g.round(1).to_string())


if __name__ == "__main__":
    main()
