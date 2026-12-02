"""Phase 2: value of forecasts and of forecast accuracy.

1. Schedule each test day on each forecast (and on actual prices), settle at
   actual prices (base daily MILP, 50% SOC at midnight).
2. Synthetic experiment: forecast = actual + noise, either independent per
   period or one common level error per day, for a grid of noise levels.
3. Shape-aware metrics and how well each metric explains daily regret.
4. The same forecasts in the 48 h rolling horizon (SOC carried over).

Usage (after run_forecast.py):
    python scripts/run_forecast_backtest.py
Writes results/forecast_backtest_daily.csv, forecast_backtest_by_year.csv,
forecast_value.csv, noise_experiment.csv, metric_vs_regret.csv,
forecast_rolling_daily.csv and forecast_rolling_value.csv.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from bvf.backtest import day_row
from bvf.battery import BatteryParams, optimise_day, optimise_window, settle
from bvf.metrics import day_metrics, periods_to_fill
from bvf.strategies import map_by_clock

ROOT = Path(__file__).resolve().parents[1]
FORECASTS = ["persistence", "seasonal_naive", "lightgbm", "lightgbm_rte_load", "lightgbm_entsoe_load"]
METRICS = ["mae", "shape_mae", "rank_corr", "extreme_hit"]
IID_SIGMAS = (2.0, 5.0, 10.0, 15.0, 20.0, 30.0, 45.0, 60.0)
LEVEL_SIGMAS = (10.0, 30.0, 60.0)


def load_days(path: Path) -> list[tuple[pd.Timestamp, pd.DataFrame]]:
    fc = pd.read_csv(path, parse_dates=["day"])
    fc["time"] = pd.to_datetime(fc["time"], utc=True).dt.tz_convert("Europe/Paris")
    return [(d, g.set_index("time")) for d, g in fc.groupby("day")]


def revenue_row(day: pd.Timestamp, g: pd.DataFrame, name: str, forecast: np.ndarray,
                params: BatteryParams) -> dict:
    """Schedule on `forecast`, settle at actual prices; add accuracy metrics."""
    actual = g["price"].to_numpy()
    dt = float(g["dt"].iloc[0])
    sched = optimise_day(forecast, dt, params, binary=True)
    net = (sched.discharge_mw - sched.charge_mw) * dt
    neg = actual < 0
    k = periods_to_fill(params.energy_mwh, params.power_mw, dt)
    return {"day": day, "strategy": name, "revenue_eur": settle(sched, actual, params),
            "negative_price_revenue_eur": float(actual[neg] @ net[neg]),
            **day_metrics(forecast, actual, k)}


def backtest_chunk(days: list[tuple[pd.Timestamp, pd.DataFrame]]) -> list[dict]:
    params = BatteryParams()
    rows = []
    for day, g in days:
        rows.append(revenue_row(day, g, "perfect_foresight", g["price"].to_numpy(), params))
        for m in FORECASTS:
            rows.append(revenue_row(day, g, m, g[m].to_numpy(), params))
    return rows


def noise_run(args: tuple[str, float, list[tuple[pd.Timestamp, pd.DataFrame]]]) -> list[dict]:
    kind, sigma, days = args
    params = BatteryParams()
    rng = np.random.default_rng(int(sigma * 100) + (0 if kind == "iid" else 7))
    rows = []
    for day, g in days:
        actual = g["price"].to_numpy()
        eps = rng.normal(0, sigma, len(actual)) if kind == "iid" else np.full(len(actual), rng.normal(0, sigma))
        row = revenue_row(day, g, f"{kind}_{sigma:g}", actual + eps, params)
        rows.append({**row, "noise": kind, "sigma": sigma})
    return rows


def rolling_run(args: tuple[str, list[tuple[pd.Timestamp, pd.DataFrame]]]) -> list[dict]:
    """48 h rolling horizon on one forecast (docs/model.md, phase 2).

    Window = D and D+1; the D+1 half repeats the forecast of D by clock time
    (perfect foresight uses actual D+1). SOC restarts at 50% after a gap.
    """
    name, days = args
    params = BatteryParams()
    col = "price" if name == "perfect_foresight" else name
    e_start = params.soc_initial_frac * params.energy_mwh
    rows = []
    for i, (day, g) in enumerate(days):
        if i > 0 and days[i - 1][0] != day - pd.Timedelta(days=1):
            e_start = params.soc_initial_frac * params.energy_mwh
        dt = float(g["dt"].iloc[0])
        fc_d = g[col]
        prices, dts = [fc_d.to_numpy()], [np.full(len(g), dt)]
        if i + 1 < len(days) and days[i + 1][0] == day + pd.Timedelta(days=1):
            nxt = days[i + 1][1]
            prices.append(nxt["price"].to_numpy() if col == "price" else map_by_clock(fc_d, nxt.index))
            dts.append(np.full(len(nxt), float(nxt["dt"].iloc[0])))
        sched = optimise_window(np.concatenate(prices), np.concatenate(dts), len(g), e_start, params)
        e_start = float(sched.soc_mwh[-1])
        rows.append(day_row(day, name, sched, g["price"].to_numpy(), params, True))
    return rows


def metric_vs_regret(daily: pd.DataFrame) -> pd.DataFrame:
    """Spearman correlation of each daily metric with daily regret (PF revenue - revenue)."""
    pf = daily[daily["strategy"] == "perfect_foresight"].set_index("day")["revenue_eur"]
    real = daily[daily["strategy"] != "perfect_foresight"].copy()
    real["pf_eur"] = pf.reindex(real["day"]).to_numpy()
    real["regret_eur"] = real["pf_eur"] - real["revenue_eur"]
    # Regret as a share of the day's perfect-foresight revenue removes the
    # effect of the day's price spread (volatile days have larger errors and
    # larger regrets in euros). Days with no PF revenue are left out of it.
    pos = real["pf_eur"] > 0
    real.loc[pos, "regret_share"] = real.loc[pos, "regret_eur"] / real.loc[pos, "pf_eur"]
    rows = []
    for label, g in [("all_forecasts", real)] + list(real.groupby("strategy")):
        for m in METRICS:
            gs = g.dropna(subset=["regret_share"])
            rows.append({"sample": label, "metric": m, "days": len(g),
                         "spearman_with_regret_eur": g[m].rank().corr(g["regret_eur"].rank()),
                         "spearman_with_regret_share": gs[m].rank().corr(gs["regret_share"].rank())})
    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--forecasts", default=str(ROOT / "data" / "processed" / "forecasts.csv"))
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    days = load_days(Path(args.forecasts))
    results = ROOT / "results"

    chunks = [days[i::args.workers] for i in range(args.workers)]
    noise_jobs = [("iid", s, days) for s in IID_SIGMAS] + [("level", s, days) for s in LEVEL_SIGMAS]
    rolling_jobs = [(name, days) for name in ["perfect_foresight"] + FORECASTS]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        daily = pd.DataFrame([r for rows in pool.map(backtest_chunk, chunks) for r in rows])
        noise = pd.DataFrame([r for rows in pool.map(noise_run, noise_jobs) for r in rows])
        rolling = pd.DataFrame([r for rows in pool.map(rolling_run, rolling_jobs) for r in rows])
    daily.round(4).to_csv(results / "forecast_backtest_daily.csv", index=False)

    # 1. Real forecasts, by year
    daily["year"] = daily["day"].dt.year
    by_year = daily.groupby(["year", "strategy"]).agg(
        days=("day", "size"), revenue_eur=("revenue_eur", "sum"),
        negative_price_revenue_eur=("negative_price_revenue_eur", "sum"), day_mae=("mae", "mean"))
    by_year["revenue_eur_per_mw_year"] = by_year["revenue_eur"] * 365 / by_year["days"]
    pf = by_year.xs("perfect_foresight", level="strategy")["revenue_eur"]
    by_year["share_of_perfect_foresight_pct"] = 100 * by_year["revenue_eur"] / pf.reindex(
        by_year.index.get_level_values("year")).to_numpy()
    by_year["negative_price_share_pct"] = 100 * by_year["negative_price_revenue_eur"] / by_year["revenue_eur"]
    by_year.round(2).to_csv(results / "forecast_backtest_by_year.csv")

    # 2. All test days together: revenue, accuracy, and value of MAE between forecasts
    total = daily.groupby("strategy").agg(days=("day", "size"), revenue_eur=("revenue_eur", "sum"),
                                          day_mae=("mae", "mean"),
                                          negative_price_revenue_eur=("negative_price_revenue_eur", "sum"),
                                          shape_mae=("shape_mae", "mean"), rank_corr=("rank_corr", "mean"),
                                          extreme_hit=("extreme_hit", "mean"))
    total["revenue_eur_per_mw_year"] = total["revenue_eur"] * 365 / total["days"]
    total["share_of_perfect_foresight_pct"] = 100 * total["revenue_eur"] / total.loc["perfect_foresight", "revenue_eur"]
    total["negative_price_share_pct"] = 100 * total["negative_price_revenue_eur"] / total["revenue_eur"]
    p, l = total.loc["persistence"], total.loc["lightgbm"]
    total.loc["lightgbm", "eur_per_mw_year_per_eur_mae_vs_persistence"] = (
        (l["revenue_eur_per_mw_year"] - p["revenue_eur_per_mw_year"]) / (p["day_mae"] - l["day_mae"]))
    total.round(3).to_csv(results / "forecast_value.csv")

    # 3. Noise experiment
    n = noise.groupby(["noise", "sigma"]).agg(days=("day", "size"), revenue_eur=("revenue_eur", "sum"),
                                              day_mae=("mae", "mean"), shape_mae=("shape_mae", "mean"),
                                              rank_corr=("rank_corr", "mean"),
                                              extreme_hit=("extreme_hit", "mean")).reset_index()
    n["revenue_eur_per_mw_year"] = n["revenue_eur"] * 365 / n["days"]
    n["share_of_perfect_foresight_pct"] = 100 * n["revenue_eur"] / total.loc["perfect_foresight", "revenue_eur"]
    n.round(3).to_csv(results / "noise_experiment.csv", index=False)

    # 4. Which metric explains value?
    mv = metric_vs_regret(daily)
    mv.round(3).to_csv(results / "metric_vs_regret.csv", index=False)

    # 5. Rolling horizon on the same days, compared with the daily runs (fixed 50% SOC)
    rolling.round(4).to_csv(results / "forecast_rolling_daily.csv", index=False)
    r = rolling.groupby("strategy").agg(days=("day", "size"), rolling_eur=("revenue_eur", "sum"))
    r["daily_eur"] = total["revenue_eur"].reindex(r.index)
    r["rolling_eur_per_mw_year"] = r["rolling_eur"] * 365 / r["days"]
    r["daily_eur_per_mw_year"] = r["daily_eur"] * 365 / r["days"]
    r["rolling_share_of_perfect_foresight_pct"] = 100 * r["rolling_eur"] / r.loc["perfect_foresight", "rolling_eur"]
    r["rolling_gain_pct"] = 100 * (r["rolling_eur"] / r["daily_eur"] - 1)
    r.round(2).to_csv(results / "forecast_rolling_value.csv")

    pd.set_option("display.width", 220)
    print(by_year.round(1).to_string())
    print(total.round(2).to_string())
    print(n.round(2).to_string())
    print(mv[mv["sample"] == "all_forecasts"].round(3).to_string(index=False))
    print(r.round(1).to_string())

    # Check: rolling persistence / PF must match phase 1 (results/rolling_daily.csv)
    # except where the start or gaps differ.
    p1_path = results / "rolling_daily.csv"
    if p1_path.exists():
        p1 = pd.read_csv(p1_path, parse_dates=["day"])
        for s in ("perfect_foresight", "persistence"):
            m = rolling[rolling["strategy"] == s].merge(p1[p1["strategy"] == s], on="day", suffixes=("", "_p1"))
            diff = (m["revenue_eur"] - m["revenue_eur_p1"]).abs() > 0.01
            print(f"rolling {s}: {len(m)} days, {int(diff.sum())} differ from phase 1:",
                  [f"{d:%Y-%m-%d}" for d in m.loc[diff, "day"]])


if __name__ == "__main__":
    main()
