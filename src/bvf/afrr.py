"""Day-ahead arbitrage plus aFRR capacity (docs/model.md, extension E)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pyomo.environ as pyo

from bvf.battery import MIP_REL_GAP, SOLVER, BatteryParams


@dataclass(frozen=True)
class ReserveSchedule:
    """Day-ahead schedule and aFRR capacity held, arrays aligned with the prices."""

    charge_mw: np.ndarray
    discharge_mw: np.ndarray
    soc_mwh: np.ndarray
    reserve_up_mw: np.ndarray
    reserve_down_mw: np.ndarray
    dt_hours: float
    objective_eur: float


def optimise_day_afrr(prices: np.ndarray, up_prices: np.ndarray, down_prices: np.ndarray, dt: float,
                      params: BatteryParams, hold_hours: float = 1.0) -> ReserveSchedule:
    """Co-optimise day-ahead arbitrage and aFRR capacity for one day (MILP)."""
    b = params
    lam, pu, pd_ = (np.asarray(x, dtype=float) for x in (prices, up_prices, down_prices))
    n = len(lam)
    e_min, e_max = b.soc_min_frac * b.energy_mwh, b.soc_max_frac * b.energy_mwh
    e0 = b.soc_initial_frac * b.energy_mwh
    m = pyo.ConcreteModel()
    m.T = pyo.RangeSet(0, n - 1)
    m.c = pyo.Var(m.T, bounds=(0, b.power_mw))
    m.p = pyo.Var(m.T, bounds=(0, b.power_mw))
    m.ru = pyo.Var(m.T, bounds=(0, b.power_mw))
    m.rd = pyo.Var(m.T, bounds=(0, b.power_mw))
    m.e = pyo.Var(m.T, bounds=(e_min, e_max))
    m.u = pyo.Var(m.T, domain=pyo.Binary)

    prev = lambda m, t: e0 if t == 0 else m.e[t - 1]  # noqa: E731
    m.soc = pyo.Constraint(m.T, rule=lambda m, t: m.e[t] == prev(m, t)
                           + (b.eta_charge * m.c[t] - m.p[t] / b.eta_discharge) * dt)
    m.terminal = pyo.Constraint(expr=m.e[n - 1] == b.soc_final_frac * b.energy_mwh)
    m.only_charge = pyo.Constraint(m.T, rule=lambda m, t: m.c[t] <= b.power_mw * m.u[t])
    m.only_discharge = pyo.Constraint(m.T, rule=lambda m, t: m.p[t] <= b.power_mw * (1 - m.u[t]))
    m.head_up = pyo.Constraint(m.T, rule=lambda m, t: m.p[t] - m.c[t] + m.ru[t] <= b.power_mw)
    m.head_down = pyo.Constraint(m.T, rule=lambda m, t: m.c[t] - m.p[t] + m.rd[t] <= b.power_mw)
    up_e = hold_hours / b.eta_discharge
    down_e = hold_hours * b.eta_charge
    m.energy_up_start = pyo.Constraint(m.T, rule=lambda m, t: prev(m, t) - m.ru[t] * up_e >= e_min)
    m.energy_up_end = pyo.Constraint(m.T, rule=lambda m, t: m.e[t] - m.ru[t] * up_e >= e_min)
    m.energy_down_start = pyo.Constraint(m.T, rule=lambda m, t: prev(m, t) + m.rd[t] * down_e <= e_max)
    m.energy_down_end = pyo.Constraint(m.T, rule=lambda m, t: m.e[t] + m.rd[t] * down_e <= e_max)

    m.obj = pyo.Objective(expr=sum(
        (float(lam[t]) * (m.p[t] - m.c[t]) + float(pu[t]) * m.ru[t] + float(pd_[t]) * m.rd[t]
         - b.degradation_cost_eur_per_mwh * (m.p[t] + m.c[t])) * dt for t in m.T), sense=pyo.maximize)

    opt = pyo.SolverFactory(SOLVER)
    opt.highs_options["mip_rel_gap"] = MIP_REL_GAP
    res = opt.solve(m)
    if res.solver.termination_condition != pyo.TerminationCondition.optimal:
        raise RuntimeError(f"Solver did not reach optimality: {res.solver.termination_condition}")
    get = lambda v: np.array([pyo.value(v[t]) for t in m.T])  # noqa: E731
    return ReserveSchedule(get(m.c), get(m.p), get(m.e), get(m.ru), get(m.rd), dt, float(pyo.value(m.obj)))


def settle_afrr(s: ReserveSchedule, prices: np.ndarray, up_prices: np.ndarray, down_prices: np.ndarray,
                params: BatteryParams) -> dict[str, float]:
    """Revenue (EUR) of a schedule at actual prices, split into day-ahead and aFRR capacity."""
    dt = s.dt_hours
    da = float(np.sum(np.asarray(prices) * (s.discharge_mw - s.charge_mw)) * dt)
    wear = params.degradation_cost_eur_per_mwh * float(np.sum(s.discharge_mw + s.charge_mw)) * dt
    up = float(np.sum(np.asarray(up_prices) * s.reserve_up_mw) * dt)
    down = float(np.sum(np.asarray(down_prices) * s.reserve_down_mw) * dt)
    return {"day_ahead_eur": da - wear, "afrr_up_eur": up, "afrr_down_eur": down, "total_eur": da - wear + up + down}
