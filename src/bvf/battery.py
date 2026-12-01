"""Daily battery arbitrage model (LP or MILP), formulated in docs/model.md."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd
import pyomo.environ as pyo

SOLVER = "appsi_highs"
# HiGHS stops at a 1e-4 relative MIP gap by default; tighten it so that MILP
# results are optimal to well below a cent per day.
MIP_REL_GAP = 1e-7


@dataclass(frozen=True)
class BatteryParams:
    """Technical and economic battery parameters."""

    power_mw: float = 1.0
    energy_mwh: float = 2.0
    round_trip_efficiency: float = 0.90
    soc_min_frac: float = 0.0
    soc_max_frac: float = 1.0
    soc_initial_frac: float = 0.5
    soc_final_frac: float = 0.5
    # Per MWh of charge + discharge throughput; see docs/assumptions.md.
    degradation_cost_eur_per_mwh: float = 4.0
    max_cycles_per_day: float | None = None

    @property
    def eta_charge(self) -> float:
        return math.sqrt(self.round_trip_efficiency)

    @property
    def eta_discharge(self) -> float:
        return math.sqrt(self.round_trip_efficiency)


@dataclass(frozen=True)
class DaySchedule:
    """Optimal schedule for one delivery day (arrays aligned with the prices)."""

    charge_mw: np.ndarray
    discharge_mw: np.ndarray
    soc_mwh: np.ndarray  # SOC at the end of each period
    dt_hours: float
    objective_eur: float


def build_model(prices: np.ndarray, dt: float | np.ndarray, params: BatteryParams, binary: bool,
                e_start: float | None = None, terminal_value: float | None = None) -> pyo.ConcreteModel:
    """Build the Pyomo model. `binary=True` gives the MILP.

    `dt` may be one value or one per period (a window can span the MTU switch).
    With `terminal_value=None` the final SOC is fixed (base model); otherwise
    it is free and each MWh left at the end is worth `terminal_value` EUR.
    """
    b = params
    n = len(prices)
    dts = np.broadcast_to(np.asarray(dt, dtype=float), (n,))
    m = pyo.ConcreteModel()
    m.T = pyo.RangeSet(0, n - 1)
    m.c = pyo.Var(m.T, bounds=(0, b.power_mw))
    m.p = pyo.Var(m.T, bounds=(0, b.power_mw))
    m.e = pyo.Var(m.T, bounds=(b.soc_min_frac * b.energy_mwh, b.soc_max_frac * b.energy_mwh))
    e0 = b.soc_initial_frac * b.energy_mwh if e_start is None else e_start

    def soc_rule(m: pyo.ConcreteModel, t: int) -> pyo.Expression:
        prev = e0 if t == 0 else m.e[t - 1]
        return m.e[t] == prev + (b.eta_charge * m.c[t] - m.p[t] / b.eta_discharge) * float(dts[t])

    m.soc = pyo.Constraint(m.T, rule=soc_rule)
    if terminal_value is None:
        m.terminal = pyo.Constraint(expr=m.e[n - 1] == b.soc_final_frac * b.energy_mwh)

    if b.max_cycles_per_day is not None:
        m.cycles = pyo.Constraint(
            expr=sum(m.p[t] * float(dts[t]) for t in m.T) <= b.max_cycles_per_day * b.energy_mwh * dts.sum() / 24)

    if binary:
        m.u = pyo.Var(m.T, domain=pyo.Binary)
        m.only_charge = pyo.Constraint(m.T, rule=lambda m, t: m.c[t] <= b.power_mw * m.u[t])
        m.only_discharge = pyo.Constraint(m.T, rule=lambda m, t: m.p[t] <= b.power_mw * (1 - m.u[t]))

    revenue = sum(float(prices[t]) * (m.p[t] - m.c[t]) * float(dts[t]) for t in m.T)
    wear = b.degradation_cost_eur_per_mwh * sum((m.p[t] + m.c[t]) * float(dts[t]) for t in m.T)
    stored = 0 if terminal_value is None else terminal_value * m.e[n - 1]
    m.obj = pyo.Objective(expr=revenue - wear + stored, sense=pyo.maximize)
    return m


def _solve(m: pyo.ConcreteModel) -> tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    opt = pyo.SolverFactory(SOLVER)
    opt.highs_options["mip_rel_gap"] = MIP_REL_GAP
    result = opt.solve(m)
    status = result.solver.termination_condition
    if status != pyo.TerminationCondition.optimal:
        raise RuntimeError(f"Solver did not reach optimality: {status}")
    get = lambda var: np.array([pyo.value(var[t]) for t in m.T])  # noqa: E731
    return get(m.c), get(m.p), get(m.e), float(pyo.value(m.obj))


def optimise_day(prices: pd.Series | np.ndarray, dt: float, params: BatteryParams, binary: bool = True) -> DaySchedule:
    """Solve the daily arbitrage problem on the given (forecast or actual) prices."""
    c, p, e, obj = _solve(build_model(np.asarray(prices, dtype=float), dt, params, binary))
    return DaySchedule(c, p, e, dt, obj)


def optimise_window(prices: np.ndarray, dts: np.ndarray, n_exec: int, e_start: float,
                    params: BatteryParams, binary: bool = True) -> DaySchedule:
    """Rolling-horizon step: optimise the whole window, return the first `n_exec` periods.

    Terminal value of stored energy: v = eta_d * mean(prices) - degradation cost
    (see docs/model.md, extension A). The executed part must have a single dt.
    """
    lam = np.asarray(prices, dtype=float)
    v = max(0.0, params.eta_discharge * float(lam.mean()) - params.degradation_cost_eur_per_mwh)
    c, p, e, obj = _solve(build_model(lam, dts, params, binary, e_start=e_start, terminal_value=v))
    dt_exec = np.unique(np.asarray(dts)[:n_exec])
    if len(dt_exec) != 1:
        raise ValueError("Executed periods must share one period length.")
    return DaySchedule(c[:n_exec], p[:n_exec], e[:n_exec], float(dt_exec[0]), obj)


def settle(schedule: DaySchedule, actual_prices: pd.Series | np.ndarray, params: BatteryParams) -> float:
    """Revenue (EUR) of a schedule paid at actual prices, net of degradation cost."""
    pi = np.asarray(actual_prices, dtype=float)
    net = schedule.discharge_mw - schedule.charge_mw
    throughput = (schedule.discharge_mw + schedule.charge_mw) * schedule.dt_hours
    return float(np.sum(pi * net * schedule.dt_hours) - params.degradation_cost_eur_per_mwh * throughput.sum())
