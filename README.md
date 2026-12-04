# What is a battery worth in France?

[![tests](https://github.com/tianzhaowuu/battery-value-france/actions/workflows/tests.yml/badge.svg)](https://github.com/tianzhaowuu/battery-value-france/actions/workflows/tests.yml)

*From day-ahead trading backtests to 2035 power-mix scenarios, in Python (Pyomo) and Julia (JuMP).*

**In short**
- **Day-ahead arbitrage is worth €45–59k per MW a year to a 1 MW / 2 MWh battery in 2023–2025 with perfect foresight; about 70% of that is reachable with information available at gate closure.** Carrying energy across midnight adds 7–21%; the 15-minute market adds 18% in theory but only 6% with a naive forecast.
- **A better price forecast is worth what it gets right about the shape of the day, not its MAE.** LightGBM lifts the reachable share from 70% to 79% (83% with a rolling horizon); within-day rank correlation explains lost value far better than MAE.
- **For the first MW, a battery that also sells aFRR capacity to RTE earns 4.5 to 7.6 times its day-ahead-only revenue** (2024–2026, ENTSO-E prices, RTE's rules for how long it must hold full activation), but the market is small (under 1 GW each way) and already saturating: prices fell from 42 to 10 EUR/MW/h upward between September 2024 and November 2026.
- **In a least-cost 2035 French system, keeping the existing 61.4 GW nuclear fleet is cheapest in every weather year and trade setting tested, and batteries are not built for energy alone:** arbitrage pays a 2-hour battery a fifth to a third of its cost. They appear only when the system must hold more reserve than its hydro can (3 GW or more each way), as one-hour batteries.

| | 2025 (latest full year) |
|---|---|
| **Upper bound** (perfect foresight) | **€58.5k per MW** |
| **Share reachable with information available at gate closure** (D-1 prices as forecast) | **69%** (65–73% in 2023–2026) |
| **Extra revenue from carrying energy across midnight** (rolling 48 h horizon vs. fixed 50% SOC, D-1 prices) | **+17%** |

![Cumulative revenue by strategy](results/fig_cumulative_revenue.png)

## Phase 1 — Day-ahead arbitrage backtest

A 1 MW / 2 MWh battery (90% round trip, 4 €/MWh degradation cost) trading only on the French day-ahead market, January 2023 to November 2026. Each strategy schedules with what it could know at gate closure (D-1 12:00) and is settled at actual prices; a test enforces the information set.

| Year | Perfect foresight | Persistence MILP | Greedy heuristic | Half-capacity rule |
|---|---|---|---|---|
| 2023 | 47,034 | 33,141 (70%) | 33,240 (71%) | 15,706 (33%) |
| 2024 | 44,891 | 29,103 (65%) | 29,167 (65%) | 15,143 (34%) |
| 2025 | 58,539 | 40,236 (69%) | 40,469 (69%) | 20,946 (36%) |
| 2026 (Jan–Nov, annualised) | 100,772 | 73,252 (73%) | 73,290 (73%) | 36,444 (36%) |

€/MW/yr. With a naive forecast, a greedy heuristic earns as much as the MILP: the forecast, not the optimiser, is the bottleneck. A fleet the size of today's French batteries (1.6 GW) would earn about a third less per MW from day-ahead arbitrage.

**Adding aFRR capacity.** When the same battery can also sell upward and downward aFRR capacity in RTE's daily auction, it earns 270–330k €/MW/yr with D-1 prices as forecasts, against 37–73k from day-ahead alone. How long it must sustain full activation follows from RTE's programming rules: 2 h until January 2026, 1.25 h since the move to 15-minute steps. It is the value for one MW in a market of under 1 GW, and above a market benchmark mainly because the model ignores availability, fees and rejected bids.

![Revenue by stream](results/fig_revenue_stack.png)

**Details:** [docs/results_phase1.md](docs/results_phase1.md) (rolling horizon, 15-minute resolution, fleet price impact, revenue stack, aFRR, sensitivity, LP vs MILP).

## Phase 2 — Price forecasting and the value of accuracy

| Forecast (2024-01 to 2026-11) | MAE (€/MWh) | Revenue (€/MW/yr) | Share of perfect foresight |
|---|---|---|---|
| Perfect foresight | 0 | 67,043 | 100% |
| **LightGBM** (past prices + calendar) | **21.7** | **52,934** | **79%** |
| Persistence (D-1) | 23.6 | 46,852 | 70% |
| Seasonal naive (D-7) | 35.1 | 46,645 | 70% |

![Accuracy vs value](results/fig_accuracy_vs_value.png)

Persistence and seasonal naive have very different MAEs but earn the same; a forecast with a large but constant daily error keeps 98% of the value. What matters is which hours are cheapest and most expensive.

**Details:** [docs/results_phase2.md](docs/results_phase2.md) (shape metrics, noise experiment, load forecasts, rolling horizon).

## Phase 3 — French capacity expansion in Julia/JuMP

A least-cost model of the French power system in 2035 (580 TWh of demand), hourly over a full weather year, with nuclear, wind, solar, gas, batteries, existing pumped storage and trade with five neighbours whose prices react to French exports and imports. Costs are France's rows of OECD NEA & EPRI, *The Costs of Generating Electricity 2025*. Cross-checked with NEA's Posy2.jl (same costs to within 2 × 10⁻⁶ under identical conventions).

![System cost and battery value vs nuclear capacity](results/fig_capacity_scenarios.png)

- Keeping the existing 61.4 GW nuclear fleet is least cost in all three weather years (2023–2025) and three neighbour-response settings; 60 GW costs 0.9–1.5% more, 70 GW 14–16% more.
- How neighbours react changes the rest of the mix: from price-taker to the estimated response, imports halve (104 → 52 TWh) and about 17 GW more onshore wind is built.
- A battery would earn 24–41k USD/MW/yr from energy arbitrage with trade, against about 134k of annual cost, so none is built without a reserve requirement.
- **Adding a reserve requirement (v4):** at today's 1 GW each way, lakes and pumped storage cover it and still no battery is built. At 3 GW, 0.3–1.6 GW of one-hour batteries appear; at 6 GW, 3.3–4.7 GW. System cost rises by at most 2.2%.

**Details:** [docs/results_phase3.md](docs/results_phase3.md) (tables by nuclear level, weather years, neighbour slopes, Posy2 cross-check, reserve requirement). Model: [docs/model.md](docs/model.md).

## Assumptions and limitations

All sources are in [`docs/assumptions.md`](docs/assumptions.md).

- **Price-taker** in the main results: a single 1 MW battery does not move prices. A fleet the size of today's French batteries would earn about 30–34% less per MW from day-ahead arbitrage in 2024–2025 (see the price-taker check in [docs/results_phase1.md](docs/results_phase1.md)).
- **Day-ahead only** in the main results. aFRR capacity is added as an extension with a simplified model (no activation energy, holding time inferred from RTE's programming rules, price-taker in a small market); no FCR, intraday or capacity-mechanism revenue; no grid fees or taxes.
- Degradation cost 4 €/MWh of charge + discharge throughput, after Schaurecker et al., *Applied Energy* (2026), [arXiv:2504.06932](https://arxiv.org/abs/2504.06932).
- Round-trip efficiency 90%, SOC limits 0–100%, no daily cycle cap.
- The rolling-horizon terminal value is a simple heuristic; a different choice would shift the rolling results somewhat.
- Phase 2 forecasts use only past prices and calendar features. A load forecast (ENTSO-E or RTE) added almost nothing; wind and solar forecasts, fuel and carbon prices are untested because their publication times are not verified.
- Prices come from the Energy-Charts API (Fraunhofer ISE). They match the ENTSO-E Transparency Platform exactly on all 64,899 periods from 2023-01 to 2026-11 ([`results/price_source_check.csv`](results/price_source_check.csv), `python scripts/compare_price_sources.py`).

## Reproduce

```powershell
conda env create -f environment.yml
conda activate bvf
pip install -e .
pytest
python scripts/run_backtest.py         # results/backtest_*.csv, results/rolling_*.csv
python scripts/compare_lp_milp.py      # results/lp_vs_milp_by_year.csv
python scripts/compare_resolution.py   # results/resolution_*.csv
python scripts/run_sensitivity.py      # results/sensitivity.csv
python scripts/prepare_afrr_data.py    # data/processed/afrr_capacity.csv, results/afrr_inputs.csv (needs ENTSOE_API_KEY)
python scripts/run_afrr.py             # results/afrr_*.csv (about 10 min)
python scripts/estimate_price_impact.py  # results/price_impact_*.csv (about 10 min)
python scripts/run_forecast.py         # data/processed/forecasts.csv, results/forecast_accuracy.csv
python scripts/run_forecast_backtest.py  # results/forecast_*.csv, noise_experiment.csv, metric_vs_regret.csv (about 7 min)
python scripts/compare_price_sources.py  # results/price_source_check.csv (needs ENTSOE_API_KEY in .env)
python scripts/export_prices.py        # data/processed/day_ahead_prices.csv (input for Julia)
python scripts/prepare_system_data.py --year 2024  # data/processed/system_2024.csv (repeat for 2023 and 2025)
python scripts/prepare_trade_data.py --year 2024   # data/processed/trade_2024.csv, results/trade_inputs_2024.csv (needs ENTSOE_API_KEY; repeat for 2023 and 2025)
python scripts/estimate_neighbour_slopes.py --year 2024  # results/neighbour_price_slopes.csv (needs ENTSOE_API_KEY)
julia --project=julia -e "using Pkg; Pkg.instantiate()"
julia --project=julia julia/test/runtests.jl
julia --project=julia julia/scripts/compare_battery.jl  # results/julia_vs_python_battery.csv
julia --project=julia julia/scripts/run_scenarios.jl 2024 2035_trade 1    # results/capacity/2035_trade_2024_s1.csv (about 1 h per run)
julia --project=julia julia/scripts/run_scenarios.jl 2024 2035_trade 0.5
julia --project=julia julia/scripts/run_scenarios.jl 2024 2035_trade 0
julia --project=julia julia/scripts/run_scenarios.jl 2023 2035_trade 1
julia --project=julia julia/scripts/run_scenarios.jl 2025 2035_trade 1
julia --project=julia julia/scripts/run_scenarios.jl 2024 2035_no_trade
julia --project=julia julia/scripts/run_scenarios.jl 2024 2024_trade 1
julia --project=julia julia/scripts/run_reserves.jl 3 thermal    # results/reserves/*.csv; also 0, 1, 6 GW and storage_only (about 20 min each)
julia +1.12 --project=julia/posy -e "using Pkg; Pkg.instantiate()"
julia +1.12 --project=julia/posy julia/posy/cross_check.jl  # results/posy_cross_check.csv (about 30 min)
python scripts/make_figures.py         # results/fig_*.png, results/capacity_scenarios.csv, results/reserve_scenarios.csv
```

Raw data is downloaded on first run and cached in `data/raw/` (not committed).

## Data

Day-ahead prices for the FR bidding zone from the [Energy-Charts API](https://api.energy-charts.info/) (Fraunhofer ISE), licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); the API attributes the data to Bundesnetzagentur | SMARD.de. National load, wind and solar from RTE [eCO2mix](https://odre.opendatasoft.com/explore/dataset/eco2mix-national-cons-def/) via the ODRÉ open-data platform. Load forecasts, neighbour prices, cross-border schedules, offshore wind and aFRR capacity prices from the [ENTSO-E Transparency Platform](https://transparency.entsoe.eu/). Prices for 2026-11-21 are missing in both price sources, so that day and the next are excluded.

## Author

Tianzhao Wu

## License

MIT — see [LICENSE](LICENSE).
