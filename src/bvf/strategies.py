"""Scheduling strategies and the information-set check.

Every strategy returns the prices it schedules on, together with the
publication times of all data it used. `check_information_set` then verifies
that each input was public before day-ahead gate closure (D-1 12:00
Europe/Brussels, same time zone as Europe/Paris).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from bvf.battery import BatteryParams, DaySchedule, optimise_day
from bvf.timeutils import MARKET_TZ

GATE_CLOSURE_HOUR = 12
# Conservative publication time of day-ahead results for delivery day X:
# 13:00 on X-1 (final SDAC results are due 12:57; see docs/assumptions.md).
DA_PUBLICATION_HOUR = 13


@dataclass(frozen=True)
class Forecast:
    """Prices a strategy schedules on, and when its inputs became public."""

    prices: np.ndarray
    inputs_published_at: list[pd.Timestamp]


def gate_closure(delivery_day: pd.Timestamp) -> pd.Timestamp:
    """Day-ahead gate closure for a delivery day: D-1 12:00 local time."""
    day = pd.Timestamp(delivery_day.date())
    return (day - pd.Timedelta(days=1) + pd.Timedelta(hours=GATE_CLOSURE_HOUR)).tz_localize(MARKET_TZ)


def da_publication_time(delivery_day: pd.Timestamp) -> pd.Timestamp:
    """When the day-ahead prices of `delivery_day` became public."""
    day = pd.Timestamp(delivery_day.date())
    return (day - pd.Timedelta(days=1) + pd.Timedelta(hours=DA_PUBLICATION_HOUR)).tz_localize(MARKET_TZ)


def check_information_set(delivery_day: pd.Timestamp, forecast: Forecast) -> bool:
    """True if every input was published strictly before gate closure."""
    gc = gate_closure(delivery_day)
    return all(t < gc for t in forecast.inputs_published_at)


def perfect_foresight(day: pd.Timestamp, actual: pd.Series, history: pd.Series) -> Forecast:
    """Schedule on the actual prices of day D (upper bound, not feasible)."""
    return Forecast(actual.to_numpy(), [da_publication_time(day)])


def persistence(day: pd.Timestamp, actual: pd.Series, history: pd.Series) -> Forecast:
    """Forecast D with the prices of D-1 at the same local clock time.

    Handles DST (missing or repeated hour) and the hourly to 15-min switch
    by matching each target period to the latest D-1 period that starts at
    or before the same wall-clock time.
    """
    prev_day = (day - pd.Timedelta(days=1)).date()
    prev = history[history.index.date == prev_day]
    if prev.empty:
        raise ValueError(f"No prices for {prev_day}")
    prev_clock = prev.index.hour * 60 + prev.index.minute
    prev_by_clock = pd.Series(prev.to_numpy(), index=prev_clock).groupby(level=0).first()
    target_clock = actual.index.hour * 60 + actual.index.minute
    pos = np.searchsorted(prev_by_clock.index.to_numpy(), target_clock, side="right") - 1
    values = prev_by_clock.to_numpy()[np.clip(pos, 0, None)]
    return Forecast(values, [da_publication_time(pd.Timestamp(prev_day))])


STRATEGIES = {"perfect_foresight": perfect_foresight, "persistence": persistence}


def rule_based_schedule(forecast: np.ndarray, dt: float, params: BatteryParams) -> DaySchedule:
    """Charge in the cheapest periods, discharge in the most expensive ones.

    Moves exactly half the capacity once per day: grid energy
    E/2 / eta_c is charged and E/2 * eta_d discharged, so SOC returns to 50%
    and stays within [0, E] whatever the order. Trades only if the forecast
    spread covers the round-trip losses.
    """
    n = len(forecast)
    e_half = params.soc_initial_frac * params.energy_mwh
    charge_e = e_half / params.eta_charge
    discharge_e = e_half * params.eta_discharge
    charge = _fill_periods(np.argsort(forecast, kind="stable"), charge_e, params.power_mw, dt, n)
    discharge = _fill_periods(np.argsort(-forecast, kind="stable"), discharge_e, params.power_mw, dt, n)
    wear = params.degradation_cost_eur_per_mwh * (charge_e + discharge_e)
    if np.any((charge > 0) & (discharge > 0)) or (
        float(forecast @ (discharge - charge)) * dt <= wear
    ):
        charge = discharge = np.zeros(n)
    soc = e_half + np.cumsum(params.eta_charge * charge * dt - discharge / params.eta_discharge * dt)
    value = float(forecast @ (discharge - charge) * dt) - params.degradation_cost_eur_per_mwh * float(
        np.sum(charge + discharge) * dt)
    return DaySchedule(charge, discharge, soc, dt, value)


def _fill_periods(order: np.ndarray, energy: float, power: float, dt: float, n: int) -> np.ndarray:
    """Allocate `energy` at full power to periods in `order`, last one partial."""
    out = np.zeros(n)
    remaining = energy
    for t in order:
        if remaining <= 0:
            break
        out[t] = min(power, remaining / dt)
        remaining -= out[t] * dt
    return out


def schedule(strategy: str, day: pd.Timestamp, actual: pd.Series, history: pd.Series,
             dt: float, params: BatteryParams) -> tuple[DaySchedule, Forecast]:
    """Build the schedule for one day under a named strategy."""
    if strategy == "rule_based":
        fc = persistence(day, actual, history)
        return rule_based_schedule(fc.prices, dt, params), fc
    fc = STRATEGIES[strategy](day, actual, history)
    return optimise_day(fc.prices, dt, params, binary=True), fc
