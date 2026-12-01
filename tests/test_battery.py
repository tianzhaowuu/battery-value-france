"""Tests for the daily battery model."""

import numpy as np
import pytest

from bvf.battery import BatteryParams, optimise_day, settle

P = BatteryParams()
TOL = 1e-6

# A day with a negative-price trough and an evening peak.
PRICES = np.array([40, 35, 30, 20, 5, -10, -50, -80, -60, -20, 0, 10,
                   15, 20, 30, 50, 80, 120, 150, 130, 90, 70, 60, 50], dtype=float)


@pytest.mark.parametrize("binary", [False, True])
def test_soc_within_bounds_and_terminal(binary: bool) -> None:
    s = optimise_day(PRICES, 1.0, P, binary=binary)
    assert s.soc_mwh.min() >= P.soc_min_frac * P.energy_mwh - TOL
    assert s.soc_mwh.max() <= P.soc_max_frac * P.energy_mwh + TOL
    assert s.soc_mwh[-1] == pytest.approx(P.soc_final_frac * P.energy_mwh, abs=TOL)


@pytest.mark.parametrize("binary", [False, True])
def test_energy_conservation(binary: bool) -> None:
    s = optimise_day(PRICES, 1.0, P, binary=binary)
    stored = P.eta_charge * s.charge_mw.sum() - s.discharge_mw.sum() / P.eta_discharge
    assert stored * s.dt_hours == pytest.approx(s.soc_mwh[-1] - P.soc_initial_frac * P.energy_mwh, abs=1e-6)


def test_milp_never_charges_and_discharges_together() -> None:
    s = optimise_day(PRICES, 1.0, P, binary=True)
    assert np.all(np.minimum(s.charge_mw, s.discharge_mw) <= TOL)


def test_lp_burns_energy_at_negative_prices() -> None:
    p0 = BatteryParams(degradation_cost_eur_per_mwh=0.0)
    lp = optimise_day(PRICES, 1.0, p0, binary=False)
    milp = optimise_day(PRICES, 1.0, p0, binary=True)
    simultaneous = np.minimum(lp.charge_mw, lp.discharge_mw) > TOL
    assert simultaneous.any()
    assert np.all(PRICES[simultaneous] < 0)
    assert lp.objective_eur >= milp.objective_eur - TOL


def test_no_trade_on_flat_prices() -> None:
    s = optimise_day(np.full(24, 50.0), 1.0, P, binary=True)
    assert s.objective_eur == pytest.approx(0.0, abs=TOL)


def test_settle_equals_objective_under_perfect_foresight() -> None:
    s = optimise_day(PRICES, 1.0, P, binary=True)
    assert settle(s, PRICES, P) == pytest.approx(s.objective_eur, abs=1e-6)


def test_quarter_hour_day_respects_power_limit() -> None:
    prices = np.repeat(PRICES, 4)
    s = optimise_day(prices, 0.25, P, binary=True)
    assert s.charge_mw.max() <= P.power_mw + TOL
    # Same price shape at finer resolution cannot be worth less.
    hourly = optimise_day(PRICES, 1.0, P, binary=True)
    assert s.objective_eur >= hourly.objective_eur - 1e-6
