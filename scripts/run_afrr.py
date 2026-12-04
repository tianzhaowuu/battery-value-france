"""Day-ahead arbitrage plus aFRR capacity (docs/model.md, extension E).

Usage (after python scripts/prepare_afrr_data.py):
    python scripts/run_afrr.py
Outputs:
    results/afrr_daily.csv     one row per day, strategy and holding time
    results/afrr_by_year.csv   revenue per MW and year, split into day-ahead and aFRR capacity
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from bvf.afrr import optimise_day_afrr, settle_afrr
from bvf.battery import BatteryParams, optimise_day, settle
from bvf.data import load_energy_charts
from bvf.strategies import map_by_clock
from bvf.timeutils import MARKET_TZ, clean_prices, split_days

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
HOLD_HOURS = (0.5, 1.0, 2.0, "rules")
# "rules": time to change a battery's set point through RTE's programming process (docs/assumptions.md):
# 60 min neutralisation delay + one programming step (1 h until 26 January 2026, 15 min from 27 January 2026).
GATE_15MIN = pd.Timestamp("2026-01-27")


def rules_hold_hours(day: pd.Timestamp) -> float:
    return 1.0 + (0.25 if day >= GATE_15MIN else 1.0)


def main() -> None:
    params = BatteryParams()
    afrr = pd.read_csv(ROOT / "data" / "processed" / "afrr_capacity.csv", index_col="time_utc", parse_dates=True)
    afrr.index = afrr.index.tz_convert(MARKET_TZ)
    afrr = afrr[["afrr_price_up", "afrr_price_down"]].dropna()
    start = afrr.index.min().strftime("%Y-%m-%d")
    prices = clean_prices(load_energy_charts(start, "2026-11-30"))
    days = {d: (p, dt) for d, p, dt in split_days(prices)}

    def reserve_prices(day: pd.Timestamp, index: pd.DatetimeIndex) -> tuple[np.ndarray, np.ndarray] | None:
        a = afrr[afrr.index.date == day.date()]
        if len(a) < 23:
            return None
        return map_by_clock(a["afrr_price_up"], index), map_by_clock(a["afrr_price_down"], index)

    rows = []
    for day, (p, dt) in days.items():
        prev = day - pd.Timedelta(days=1)
        if prev not in days:
            continue
        actual = reserve_prices(day, p.index)
        fc_res = reserve_prices(prev, p.index)
        if actual is None or fc_res is None:
            continue
        up, down = actual
        lam = p.to_numpy()
        fc_lam = map_by_clock(days[prev][0], p.index)
        base = {"day": day.date(), "year": day.year, "periods": len(lam)}
        for strategy, f_lam, f_up, f_down in (("perfect_foresight", lam, up, down),
                                              ("persistence", fc_lam, *fc_res)):
            da = optimise_day(f_lam, dt, params)
            rows.append(base | {"strategy": strategy, "afrr": False, "hold_hours": "none",
                                "day_ahead_eur": settle(da, lam, params), "afrr_up_eur": 0.0, "afrr_down_eur": 0.0,
                                "reserve_up_mw": 0.0, "reserve_down_mw": 0.0})
            for h in HOLD_HOURS:
                hh = rules_hold_hours(day) if h == "rules" else h
                s = optimise_day_afrr(f_lam, f_up, f_down, dt, params, hold_hours=hh)
                r = settle_afrr(s, lam, up, down, params)
                rows.append(base | {"strategy": strategy, "afrr": True, "hold_hours": h,
                                    "day_ahead_eur": r["day_ahead_eur"], "afrr_up_eur": r["afrr_up_eur"],
                                    "afrr_down_eur": r["afrr_down_eur"],
                                    "reserve_up_mw": float(s.reserve_up_mw.mean()),
                                    "reserve_down_mw": float(s.reserve_down_mw.mean())})
        if len(rows) % 400 == 0:
            print(day.date(), flush=True)

    daily = pd.DataFrame(rows)
    daily["total_eur"] = daily[["day_ahead_eur", "afrr_up_eur", "afrr_down_eur"]].sum(axis=1)
    RESULTS.mkdir(exist_ok=True)
    daily.round(4).to_csv(RESULTS / "afrr_daily.csv", index=False)

    keys = ["year", "strategy", "afrr", "hold_hours"]
    daily["hold_hours"] = daily["hold_hours"].astype(str)
    g = daily.groupby(keys).agg(
        days=("total_eur", "size"), day_ahead=("day_ahead_eur", "sum"), afrr_up=("afrr_up_eur", "sum"),
        afrr_down=("afrr_down_eur", "sum"), total=("total_eur", "sum"),
        reserve_up_mw=("reserve_up_mw", "mean"), reserve_down_mw=("reserve_down_mw", "mean"))
    for c in ("day_ahead", "afrr_up", "afrr_down", "total"):
        g[f"{c}_eur_per_mw_year"] = g[c] / params.power_mw * 365 / g["days"]
    g = g.drop(columns=["day_ahead", "afrr_up", "afrr_down", "total"])
    da_only = g.xs(False, level="afrr")["total_eur_per_mw_year"].droplevel("hold_hours")
    idx = g.index.droplevel(["afrr", "hold_hours"])
    g["vs_day_ahead_only_pct"] = 100 * (g["total_eur_per_mw_year"].to_numpy() / da_only.reindex(idx).to_numpy() - 1)
    g.round(2).to_csv(RESULTS / "afrr_by_year.csv")
    pd.set_option("display.width", 200)
    print(g.round(1).to_string())


if __name__ == "__main__":
    main()
