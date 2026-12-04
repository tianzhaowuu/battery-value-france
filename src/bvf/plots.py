"""Figures for the README. Static PNGs, one measure per axis."""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from bvf.battery import DaySchedule

# Categorical slots in fixed order (validated: light surface, CVD-safe).
COLORS = {"perfect_foresight": "#2a78d6", "persistence": "#eb6834", "greedy": "#1baf7a",
          "rule_based": "#eda100"}
LABELS = {"perfect_foresight": "Perfect foresight", "persistence": "Persistence MILP (D-1 prices)",
          "greedy": "Greedy heuristic (D-1 prices)", "rule_based": "Half-capacity rule (D-1 prices)"}
# The greedy heuristic tracks persistence within ~1%, so it is left out of
# the time-series figures to keep them readable (it is in the tables).
SHOWN = ("perfect_foresight", "persistence", "rule_based")
SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK_2 = "#52514e"
GRID = "#e4e3df"


def _style(ax: plt.Axes) -> None:
    ax.set_facecolor(SURFACE)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=INK_2, labelsize=9)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def _figure(height: float = 4.0, nrows: int = 1, **kw) -> tuple[plt.Figure, np.ndarray]:
    fig, axes = plt.subplots(nrows, 1, figsize=(8, height), facecolor=SURFACE, squeeze=False, **kw)
    for ax in axes.ravel():
        _style(ax)
    return fig, axes.ravel()


def cumulative_revenue(daily: pd.DataFrame, out: Path) -> None:
    """Cumulative settled revenue per strategy, with direct end labels."""
    fig, (ax,) = _figure()
    wide = daily.pivot(index="day", columns="strategy", values="revenue_eur").cumsum() / 1000
    for name in SHOWN:
        s = wide[name]
        ax.plot(s.index, s.to_numpy(), color=COLORS[name], linewidth=2, label=LABELS[name])
        ax.annotate(f"€{s.iloc[-1]:,.0f}k", (s.index[-1], s.iloc[-1]), xytext=(6, 0),
                    textcoords="offset points", va="center", fontsize=9, color=INK)
    ax.set_ylabel("Cumulative revenue (k€ per MW)", color=INK_2, fontsize=9)
    ax.set_title("Cumulative day-ahead arbitrage revenue, 1 MW / 2 MWh, France",
                 loc="left", fontsize=11, color=INK)
    ax.legend(frameon=False, fontsize=9, loc="upper left", labelcolor=INK)
    ax.margins(x=0.08)
    fig.tight_layout()
    fig.savefig(out, dpi=200)
    plt.close(fig)


def monthly_revenue(daily: pd.DataFrame, out: Path) -> None:
    """Monthly revenue per strategy as lines with markers."""
    fig, (ax,) = _figure()
    month = pd.to_datetime(daily["day"]).dt.to_period("M").dt.to_timestamp()
    wide = daily.assign(month=month).pivot_table(index="month", columns="strategy",
                                                 values="revenue_eur", aggfunc="sum") / 1000
    for name in SHOWN:
        ax.plot(wide.index, wide[name], color=COLORS[name], linewidth=2, marker="o",
                markersize=4, label=LABELS[name])
    ax.set_ylabel("Revenue per month (k€ per MW)", color=INK_2, fontsize=9)
    ax.set_title("Monthly revenue by strategy", loc="left", fontsize=11, color=INK)
    ax.legend(frameon=False, fontsize=9, loc="upper left", labelcolor=INK)
    ax.set_ylim(bottom=0)
    fig.tight_layout()
    fig.savefig(out, dpi=200)
    plt.close(fig)


def typical_day(prices: pd.Series, sched: DaySchedule, title: str, out: Path) -> None:
    """Price (top) and battery net power (bottom) for one day, shared time axis."""
    fig, (ax_p, ax_b) = _figure(height=5.0, nrows=2, sharex=True,
                                gridspec_kw={"height_ratios": [1, 1]})
    t = prices.index
    width = pd.Timedelta(hours=sched.dt_hours)
    t_edges = t.append(pd.DatetimeIndex([t[-1] + width]))
    ax_p.step(t_edges, np.append(prices.to_numpy(), prices.iloc[-1]), where="post", color=INK_2, linewidth=2)
    ax_p.axhline(0, color=INK_2, linewidth=0.8)
    ax_p.set_ylabel("Day-ahead price (€/MWh)", color=INK_2, fontsize=9)
    ax_p.set_title(title, loc="left", fontsize=11, color=INK)

    net = sched.discharge_mw - sched.charge_mw
    color = np.where(net >= 0, COLORS["perfect_foresight"], COLORS["persistence"])
    ax_b.bar(t, net, width=width * 0.9, align="edge", color=color)
    ax_b.axhline(0, color=INK_2, linewidth=0.8)
    ax_b.set_ylabel("Battery power (MW)\n+ discharge / − charge", color=INK_2, fontsize=9)
    ax_b.xaxis.set_major_formatter(plt.matplotlib.dates.DateFormatter("%H:%M", tz=t.tz))
    fig.tight_layout()
    fig.savefig(out, dpi=200)
    plt.close(fig)


def accuracy_vs_value(noise: pd.DataFrame, real: pd.DataFrame, out: Path) -> None:
    """Share of perfect-foresight revenue against forecast MAE.

    `noise`: results/noise_experiment.csv; `real`: results/forecast_value.csv.
    """
    fig, (ax,) = _figure(height=4.5)
    iid = noise[noise["noise"] == "iid"].sort_values("day_mae")
    lvl = noise[noise["noise"] == "level"].sort_values("day_mae")
    x0, y0 = [0.0], [100.0]
    ax.plot(x0 + iid["day_mae"].tolist(), y0 + iid["share_of_perfect_foresight_pct"].tolist(),
            color=COLORS["perfect_foresight"], linewidth=2, marker="o", markersize=5,
            label="Actual + independent noise per period")
    ax.plot(x0 + lvl["day_mae"].tolist(), y0 + lvl["share_of_perfect_foresight_pct"].tolist(),
            color=COLORS["greedy"], linewidth=2, marker="o", markersize=5,
            label="Actual + one level error per day")
    names = {"persistence": "Persistence (D-1)", "seasonal_naive": "Seasonal naive (D-7)", "lightgbm": "LightGBM"}
    for key, label in names.items():
        r = real.loc[key]
        ax.plot(r["day_mae"], r["share_of_perfect_foresight_pct"], marker="D", markersize=8,
                color=COLORS["persistence"], linestyle="none")
        offset, ha = {"persistence": ((0, -18), "center"), "lightgbm": ((8, 6), "left")}.get(key, ((8, -4), "left"))
        ax.annotate(f"{label}: {r['share_of_perfect_foresight_pct']:.0f}%", (r["day_mae"], r["share_of_perfect_foresight_pct"]),
                    xytext=offset, textcoords="offset points", fontsize=9, color=INK, ha=ha)
    ax.plot([], [], marker="D", linestyle="none", color=COLORS["persistence"], label="Real forecasts")
    ax.axhline(0, color=INK_2, linewidth=0.8)
    ax.set_xlabel("Forecast MAE (€/MWh, mean of daily MAE)", color=INK_2, fontsize=9)
    ax.set_ylabel("Revenue, % of perfect foresight", color=INK_2, fontsize=9)
    ax.set_title("Same MAE, very different value: the shape of the error matters",
                 loc="left", fontsize=11, color=INK)
    ax.legend(frameon=False, fontsize=9, loc="center right", labelcolor=INK)
    fig.tight_layout()
    fig.savefig(out, dpi=200)
    plt.close(fig)


CASE_LABELS = {"2035_trade": "2035 demand (580 TWh), with trade",
               "2035_no_trade": "2035 demand, no trade",
               "2024_trade": "2024 demand (440 TWh), with trade"}


def capacity_scenarios(df: pd.DataFrame, out: Path, main_case: str = "2035_trade") -> None:
    """Phase 3: system cost per case and battery value (main case) against nuclear capacity.

    `df`: results/capacity_scenarios.csv (fixed-nuclear scenarios are used).
    """
    d = df[(df["scenario"] != "nuclear_free") & (df["weather_year"] == 2024) & (df["slope_multiplier"] == 1)]
    d = d.sort_values("nuclear_gw")
    fig, (ax_c, ax_b) = _figure(height=6.5, nrows=2, sharex=True)
    colors = [COLORS["perfect_foresight"], COLORS["persistence"], COLORS["greedy"]]
    for color, (case, label) in zip(colors, CASE_LABELS.items()):
        g = d[d["case"] == case]
        if g.empty:
            continue
        ax_c.plot(g["nuclear_gw"], g["cost_usd_per_mwh_demand"], color=color, linewidth=2, marker="o",
                  markersize=4, label=label)
    ax_c.set_ylabel("System cost net of trade\n(USD per MWh of demand)", color=INK_2, fontsize=9)
    ax_c.set_title("Least-cost French system (2024 weather) vs nuclear capacity", loc="left", fontsize=11, color=INK)
    ax_c.legend(frameon=False, fontsize=9, loc="upper right", labelcolor=INK)
    g = d[d["case"] == main_case]
    k = g["battery_value_usd_per_mw_yr"] / 1000
    scar = k * g["battery_value_scarcity_share"]
    ax_b.bar(g["nuclear_gw"], k - scar, width=1.2, color=COLORS["perfect_foresight"], label="Other hours")
    ax_b.bar(g["nuclear_gw"], scar, width=1.2, bottom=k - scar, color=COLORS["persistence"],
             label="Scarcity hours (price at the cap)")
    ax_b.set_ylabel("Battery value, 1 MW / 2 MWh\n(k USD per MW-year, perfect foresight)", color=INK_2, fontsize=9)
    ax_b.set_xlabel("Nuclear capacity (GW)", color=INK_2, fontsize=9)
    ax_b.set_title(CASE_LABELS[main_case], loc="left", fontsize=9, color=INK_2)
    ax_b.set_ylim(0, 1.3 * k.max())
    ax_b.legend(frameon=False, fontsize=9, loc="upper center", ncol=2, labelcolor=INK)
    fig.tight_layout()
    fig.savefig(out, dpi=200)
    plt.close(fig)


def capacity_robustness(df: pd.DataFrame, out: Path, case: str = "2035_trade") -> None:
    """Phase 3 v3: system cost and battery value by weather year and neighbour price slope."""
    d = df[(df["case"] == case) & (df["scenario"] != "nuclear_free")].sort_values("nuclear_gw")
    fig, (ax_c, ax_b) = _figure(height=6.5, nrows=2, sharex=True)
    series = [(y, 1.0, c, "-", f"Weather {y}") for y, c in
              zip((2023, 2024, 2025), (COLORS["rule_based"], COLORS["perfect_foresight"], COLORS["greedy"]))]
    series += [(2024, 0.0, INK_2, ":", "Weather 2024, price-taker neighbours"),
               (2024, 0.5, INK_2, "--", "Weather 2024, half the estimated slope")]
    for y, m, color, ls, label in series:
        g = d[(d["weather_year"] == y) & (d["slope_multiplier"] == m)]
        if g.empty:
            continue
        kw = dict(color=color, linestyle=ls, linewidth=2 if ls == "-" else 1.5, marker="o", markersize=3.5, label=label)
        ax_c.plot(g["nuclear_gw"], g["cost_usd_per_mwh_demand"], **kw)
        ax_b.plot(g["nuclear_gw"], g["battery_value_usd_per_mw_yr"] / 1000, **kw)
    ax_c.set_ylabel("System cost net of trade\n(USD per MWh of demand)", color=INK_2, fontsize=9)
    ax_c.set_title("2035 demand with trade: weather years and neighbour price response", loc="left", fontsize=11,
                   color=INK)
    ax_c.legend(frameon=False, fontsize=8.5, loc="upper center", labelcolor=INK, ncol=2)
    ax_b.set_ylabel("Battery value, 1 MW / 2 MWh\n(k USD per MW-year, perfect foresight)", color=INK_2, fontsize=9)
    ax_b.set_xlabel("Nuclear capacity (GW)", color=INK_2, fontsize=9)
    ax_b.set_ylim(bottom=0)
    fig.tight_layout()
    fig.savefig(out, dpi=200)
    plt.close(fig)


STACK = [("day_ahead", "Day-ahead arbitrage", COLORS["perfect_foresight"]),
         ("afrr_capacity", "aFRR capacity (up + down)", COLORS["persistence"]),
         ("afrr_energy", "aFRR energy", COLORS["greedy"]),
         ("other", "FCR and intraday", "#a3a29d")]


def revenue_stack(bars: pd.DataFrame, out: Path) -> None:
    """Horizontal stacked bars of revenue by stream (k EUR per MW-year), one bar per row of `bars`."""
    fig, (ax,) = _figure(height=4.0)
    y = np.arange(len(bars))[::-1]
    left = np.zeros(len(bars))
    for key, label, color in STACK:
        v = bars[key].fillna(0).to_numpy()
        ax.barh(y, v, left=left, height=0.6, color=color, edgecolor=SURFACE, linewidth=2, label=label)
        for yi, li, vi in zip(y, left, v):
            if vi >= 25:
                ax.text(li + vi / 2, yi, f"{vi:,.0f}", ha="center", va="center", fontsize=8.5, color="white")
        left += v
    for yi, total in zip(y, left):
        ax.text(total + 4, yi, f"€{total:,.0f}k", va="center", fontsize=9, color=INK)
    ax.set_yticks(y, bars["label"], fontsize=9, color=INK)
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.set_xlabel("Revenue, k€ per MW and year", color=INK_2, fontsize=9)
    ax.set_xlim(0, left.max() * 1.15)
    fig.suptitle("Where a 1 MW / 2 MWh battery's revenue comes from in France", x=0.02, ha="left",
                 fontsize=11, color=INK)
    fig.legend(*ax.get_legend_handles_labels(), frameon=False, fontsize=8.5, ncol=4, loc="lower left",
               bbox_to_anchor=(0.02, 0.0), labelcolor=INK)
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    fig.savefig(out, dpi=200)
    plt.close(fig)
