import numpy as np
import pytest

from bvf.afrr import optimise_day_afrr, settle_afrr
from bvf.battery import BatteryParams, optimise_day

PRICES = np.array([40, 20, 10, 15, 60, 120, 90, 30, -5, 25, 80, 150] * 2, dtype=float)


def test_zero_reserve_prices_reduce_to_day_ahead_model():
    b = BatteryParams()
    zero = np.zeros_like(PRICES)
    s = optimise_day_afrr(PRICES, zero, zero, 1.0, b)
    assert s.objective_eur == pytest.approx(optimise_day(PRICES, 1.0, b).objective_eur, abs=1e-6)


def test_high_reserve_prices_respect_power_and_energy_headroom():
    b = BatteryParams()
    flat = np.full(24, 50.0)
    high = np.full(24, 100.0)
    s = optimise_day_afrr(flat, high, high, 1.0, b, hold_hours=1.0)
    net = s.discharge_mw - s.charge_mw
    assert np.all(net + s.reserve_up_mw <= b.power_mw + 1e-7)
    assert np.all(-net + s.reserve_down_mw <= b.power_mw + 1e-7)
    assert np.all(s.soc_mwh - s.reserve_up_mw / b.eta_discharge >= -1e-7)
    assert np.all(s.soc_mwh + s.reserve_down_mw * b.eta_charge <= b.energy_mwh + 1e-7)
    # The day starts and ends at 1 MWh: one hour of upward reserve can then be at most eta_d MW
    assert s.reserve_up_mw[0] <= b.eta_discharge + 1e-7
    assert s.reserve_up_mw[-1] <= b.eta_discharge + 1e-7
    assert s.reserve_up_mw.sum() > 0 and s.reserve_down_mw.sum() > 0


def test_settlement_at_forecast_prices_equals_objective():
    b = BatteryParams()
    rng = np.random.default_rng(0)
    up, down = rng.uniform(0, 20, 24), rng.uniform(0, 20, 24)
    s = optimise_day_afrr(PRICES, up, down, 1.0, b, hold_hours=0.5)
    assert settle_afrr(s, PRICES, up, down, b)["total_eur"] == pytest.approx(s.objective_eur, abs=1e-6)


def test_longer_holding_time_never_earns_more():
    b = BatteryParams()
    rng = np.random.default_rng(1)
    up, down = rng.uniform(0, 20, 24), rng.uniform(0, 20, 24)
    vals = [optimise_day_afrr(PRICES, up, down, 1.0, b, hold_hours=h).objective_eur for h in (0.5, 1.0, 2.0)]
    assert vals[0] >= vals[1] - 1e-6 >= vals[2] - 2e-6
