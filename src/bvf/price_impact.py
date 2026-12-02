"""Relaxing the price-taker assumption (docs/model.md, extension D).

A fleet of N MW of identical batteries shifts net demand by N * (c_t - p_t)
per MW. With a linear local supply curve, the price becomes

    lambda'_t = lambda_t + beta * N * (c_t - p_t),

with beta in EUR/MWh per MW. In a competitive equilibrium every battery is a
price-taker at lambda', which is the solution of the concave QP

    max sum_t [lambda_t (p_t - c_t) - beta N / 2 (p_t - c_t)^2] dt - wear.

HiGHS through Pyomo's appsi interface accepts only linear models, so the
convex term (beta N / 2) n^2 is replaced by z_t >= its tangents at a grid of
points (outer linearisation). With grid spacing h the error per period is at
most beta N h^2 / 8.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pyomo.environ as pyo

from bvf.battery import SOLVER, BatteryParams, build_model

TANGENTS = 81  # grid spacing 0.025 MW per MW of power


def estimate_slope(prices_hourly: pd.Series, residual_load_mw: pd.Series) -> tuple[float, float, int]:
    """Within-day OLS slope of price on residual load (EUR/MWh per MW).

    Day fixed effects remove day-level drivers (fuel and CO2 prices, season,
    nuclear availability); what remains is the intraday relation that battery
    shifting acts on. Returns (slope, R^2 of the within regression, n).
    """
    df = pd.concat({"p": prices_hourly, "r": residual_load_mw}, axis=1).dropna()
    day = df.index.tz_convert("Europe/Paris").date
    within = df - df.groupby(day).transform("mean")
    slope = float((within["p"] * within["r"]).sum() / (within["r"] ** 2).sum())
    resid = within["p"] - slope * within["r"]
    r2 = 1 - float((resid ** 2).sum() / (within["p"] ** 2).sum())
    return slope, r2, len(df)


def equilibrium_day(prices: np.ndarray, dt: float, params: BatteryParams,
                    beta_eur_per_mwh_per_mw: float, fleet_mw: float) -> dict[str, float]:
    """Competitive-equilibrium schedule of the fleet for one day (LP relaxation + QP term).

    Returns revenue per MW at the original and at the equilibrium prices, and
    the daily price spread (max - min) before and after.
    """
    lam = np.asarray(prices, dtype=float)
    m = build_model(lam, dt, params, binary=False)
    k = beta_eur_per_mwh_per_mw * fleet_mw
    if k > 0:
        m.obj.deactivate()
        grid = np.linspace(-params.power_mw, params.power_mw, TANGENTS)
        m.J = pyo.RangeSet(0, len(grid) - 1)
        m.z = pyo.Var(m.T, domain=pyo.NonNegativeReals)
        m.tangent = pyo.Constraint(m.T, m.J, rule=lambda m, t, j: m.z[t] >= k / 2 * (
            2 * grid[j] * (m.p[t] - m.c[t]) - grid[j] ** 2))
        revenue = sum(float(lam[t]) * (m.p[t] - m.c[t]) * dt for t in m.T)
        impact = sum(m.z[t] * dt for t in m.T)
        wear = params.degradation_cost_eur_per_mwh * sum((m.p[t] + m.c[t]) * dt for t in m.T)
        m.eq_obj = pyo.Objective(expr=revenue - impact - wear, sense=pyo.maximize)
    res = pyo.SolverFactory(SOLVER).solve(m)
    if res.solver.termination_condition != pyo.TerminationCondition.optimal:
        raise RuntimeError(f"Solver status {res.solver.termination_condition}")
    net = np.array([pyo.value(m.p[t]) - pyo.value(m.c[t]) for t in m.T])
    thr = np.array([pyo.value(m.p[t]) + pyo.value(m.c[t]) for t in m.T])
    lam_eq = lam - k * net
    wear_eur = params.degradation_cost_eur_per_mwh * thr.sum() * dt
    return {
        "revenue_eur_per_mw": float(lam_eq @ net * dt - wear_eur),
        "spread_before": float(lam.max() - lam.min()),
        "spread_after": float(lam_eq.max() - lam_eq.min()),
    }
