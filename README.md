# What is a battery worth in France?

*From day-ahead trading backtests to 2035 power-mix scenarios.*

A 1 MW / 2 MWh battery trading only on the French day-ahead market, January 2023 to November 2026:

| | 2025 (latest full year) |
|---|---|
| **Upper bound** (perfect foresight) | **€58.5k per MW** |
| **Share reachable with information available at gate closure** (D-1 prices as forecast) | **69%** (65–73% in 2023–2026) |
| **Extra revenue from carrying energy across midnight** (rolling 48 h horizon vs. fixed 50% SOC, D-1 prices) | **+17%** |

Better forecasts close part of the gap: a LightGBM price forecast lifts the reachable share from 70% to 79% of perfect foresight (2024-01 to 2026-11), and 83% with the rolling horizon. Value depends on getting the **shape of the day** right, not on MAE (phase 2 below).

![Cumulative revenue by strategy](results/fig_cumulative_revenue.png)

> Phase 1 (day-ahead arbitrage backtest) is complete; phase 2 (price forecasting and the value of forecast accuracy) is below; phase 3 (French capacity expansion in Julia/JuMP, cross-checked with NEA's Posy2.jl) is next.

## Results

Settled revenue per MW and year, net of degradation cost, each day optimised separately with SOC fixed at 50% at midnight. 2026 covers January–November (two days excluded for missing data) and is annualised by days covered.

| Year | Perfect foresight | Persistence MILP | Greedy heuristic | Half-capacity rule | Negative-price share of PF revenue |
|---|---|---|---|---|---|
| 2023 | 47,034 | 33,141 (70%) | 33,240 (71%) | 15,706 (33%) | 1.2% |
| 2024 | 44,891 | 29,103 (65%) | 29,167 (65%) | 15,143 (34%) | 4.4% |
| 2025 | 58,539 | 40,236 (69%) | 40,469 (69%) | 20,946 (36%) | 3.6% |
| 2026 | 100,772 | 73,252 (73%) | 73,290 (73%) | 36,444 (36%) | 4.4% |

€/MW/yr; percentages are shares of perfect foresight. Source: [`results/backtest_by_year.csv`](results/backtest_by_year.csv); monthly values in [`results/backtest_by_month.csv`](results/backtest_by_month.csv).

**The greedy heuristic matches the MILP.** On the same D-1 forecast, a simple greedy pairing of cheap and expensive periods earns as much as the optimal MILP schedule (within 1%, and in every year slightly more once settled at actual prices). With a naive forecast, the bottleneck is the forecast, not the optimiser. The half-capacity rule is much weaker because it only moves 1 MWh per day.

![Monthly revenue](results/fig_monthly_revenue.png)

### Rolling horizon vs. fixed midnight SOC

Optimising D and D+1 together at each gate closure, carrying SOC across days and valuing energy left at the end of the window, instead of forcing 50% SOC at every midnight:

| Year | Perfect foresight: daily → rolling | Persistence: daily → rolling |
|---|---|---|
| 2023 | 47,034 → 53,671 (+14%) | 33,141 → 39,061 (+18%) |
| 2024 | 44,891 → 51,534 (+15%) | 29,103 → 35,345 (+21%) |
| 2025 | 58,539 → 65,653 (+12%) | 40,236 → 47,000 (+17%) |
| 2026 | 100,772 → 107,671 (+7%) | 73,252 → 79,738 (+9%) |

The fixed 50% at midnight is a binding constraint; a likely reason is that energy bought cheaply in the afternoon or evening can be worth more the next morning than before midnight (not yet analysed in detail). The persistence strategy still passes the information-set check, because its forecast for D+1 also uses only D-1 prices. Source: [`results/rolling_vs_daily_by_year.csv`](results/rolling_vs_daily_by_year.csv).

### Value of 15-minute resolution

Since 2025-10-01 the day-ahead market clears in 15-minute periods. Scheduling on 15-min prices vs. on hourly averages (constant power within the hour), both settled at actual 15-min prices, 2025-10-01 to 2026-11-30 (424 days):

| | Hourly schedule | 15-min schedule | Gain |
|---|---|---|---|
| Perfect foresight | 77,361 €/MW/yr | 91,323 €/MW/yr | **+18%** |
| Persistence | 61,178 €/MW/yr | 64,597 €/MW/yr | +5.6% |

Most of the theoretical 15-minute value is lost with a naive forecast: D-1 prices do not predict which quarter-hours within an hour will be cheap. Source: [`results/resolution_summary.csv`](results/resolution_summary.csv).

![Example day](results/fig_typical_day.png)

### What if the battery is not alone? (price-taker check)

Everything above assumes a price-taker: one 1 MW battery that does not move prices. France had **1.6 GW** of batteries in service at the end of 2025 ([RTE](https://analysesetdonnees.rte-france.com/en/annual-review-2025/generation)). To see how much a fleet would compress the spreads it trades on:

1. Estimate how the day-ahead price moves with residual load (load − wind − solar, RTE eCO2mix) within a day, with day fixed effects: **≈ 5.3 €/MWh per GW** over 2023–2026 (4.0–7.4 by year, within-day R² 0.50–0.61).
2. Solve the competitive equilibrium of a fleet of identical 2-hour batteries with perfect foresight: every battery is a price-taker, but the fleet's charging raises and its discharging lowers prices by that slope.

| Fleet doing day-ahead arbitrage | 2024: revenue per MW (share of price-taker) | 2025 | Mean daily price spread compressed by (2025) |
|---|---|---|---|
| 0.5 GW | 38,995 (87%) | 51,889 (89%) | 5% |
| **1.6 GW** (French fleet, end 2025) | **29,817 (66%)** | **41,244 (70%)** | **15%** |
| 5 GW | 16,495 (37%) | 24,731 (42%) | 36% |
| 10 GW | 9,009 (20%) | 14,219 (24%) | 52% |

€/MW/yr, perfect foresight. If the whole current fleet did only day-ahead arbitrage, each MW would earn roughly a third less than the price-taker figure, and the 14 GW connection queue reported by RTE would compress spreads much further. This is a rough, reduced-form estimate: one linear slope for all hours, prices that already include today's batteries, and no reaction from neighbours, hydro or demand beyond what the historical relation captures. Method in [`docs/model.md`](docs/model.md) (extension D); source: [`results/price_impact_fleet.csv`](results/price_impact_fleet.csv), [`results/price_impact_slope.csv`](results/price_impact_slope.csv).

### Day-ahead arbitrage is not where most battery revenue comes from

In practice, French batteries earn most of their revenue from balancing reserves, not from the day-ahead market. Modo Energy's France benchmark, as reported by [Solmeria (2026)](https://solmeria.co/en/studies/standalone-bess-france-2026/france-bess-revenues-afrr), puts a 2-hour battery at about **€328k/MW gross** over the twelve months to autumn 2026:

| Revenue stream | k€/MW | Share |
|---|---|---|
| aFRR capacity | 192 | 59% |
| aFRR energy | 54 | 16% |
| FCR | 24 | 7% |
| Day-ahead arbitrage | 54 | 16% |
| Intraday arbitrage | 4 | 1% |

(Gross, before aggregator fees and operating costs; capacity mechanism ≈ 9 k€/MW not included; the source does not say whether the figures are modelled or observed.) So day-ahead arbitrage, the subject of this backtest, is roughly a sixth of a real battery's revenue. A real asset also splits its capacity between services, which is one reason its day-ahead revenue (54 k€/MW) is below this project's persistence result for 2026 (73 k€/MW/yr with the full battery on day-ahead). Reserve markets are small (Solmeria reports a national aFRR need of about 750 MW) and are the first to saturate as the fleet grows, which would push more batteries towards wholesale arbitrage, where the price-impact estimate above applies.

### Sensitivity (one parameter at a time, 2023-01 to 2026-11, €/MW/yr)

| Parameter | Values | Perfect foresight | Persistence |
|---|---|---|---|
| Duration | 1 h / **2 h** / 4 h | 36,024 / **61,929** / 94,570 | 23,294 / **43,252** / 68,988 |
| Round-trip efficiency | 85% / **90%** / 95% | 55,600 / **61,929** / 68,851 | 37,284 / **43,252** / 49,806 |
| Degradation cost (€/MWh throughput) | 0 / 2 / **4** / 8 | 75,123 / 68,124 / **61,929** / 51,416 | 55,851 / 49,091 / **43,252** / 33,557 |

Base case in bold. Source: [`results/sensitivity.csv`](results/sensitivity.csv).

### LP relaxation vs. MILP at negative prices

Without a binary variable, the LP can charge and discharge in the same period and "burn" energy through efficiency losses, which pays when prices are negative. With zero degradation cost the LP does this in 82–1,158 periods per year and overstates revenue by 0.05–0.24%. With the base-case degradation cost of 4 €/MWh, burning 0.1 MWh of net grid energy costs 1.9 MWh of throughput and only pays at deeply negative prices: it never happens in 2023–2025 and appears on 4 days in 2026 (34 periods, +0.07%). Source: [`results/lp_vs_milp_by_year.csv`](results/lp_vs_milp_by_year.csv).

## Phase 2 — Price forecasting and the value of accuracy

Test period 2024-01 to 2026-11 (1,061 days). Each forecast schedules the battery (daily MILP, 50% SOC at midnight) and is settled at actual prices. LightGBM uses **only past prices and calendar features**, all published before gate closure, and is retrained every month on all earlier data (expanding window). Load and wind/solar forecasts are left out of the main model until their publication times are verified; a load forecast is tested separately below ([`docs/model.md`](docs/model.md), phase 2).

| Forecast | MAE (€/MWh) | Revenue (€/MW/yr) | Share of perfect foresight | Revenue in negative-price periods |
|---|---|---|---|---|
| Perfect foresight | 0 | 67,043 | 100% | 4.2% |
| **LightGBM** | **21.7** | **52,934** | **79%** | 4.6% |
| Persistence (D-1) | 23.6 | 46,852 | 70% | 5.2% |
| Seasonal naive (D-7) | 35.1 | 46,645 | 70% | 4.6% |

MAE is the mean of daily MAEs. Source: [`results/forecast_value.csv`](results/forecast_value.csv), by year: [`results/forecast_backtest_by_year.csv`](results/forecast_backtest_by_year.csv), accuracy: [`results/forecast_accuracy.csv`](results/forecast_accuracy.csv).

**What is 1 €/MWh of MAE worth?** Moving from persistence to LightGBM lowers MAE by 1.8 €/MWh and adds 6,081 €/MW/yr, i.e. **≈ 3,350 €/MW/yr per €/MWh of MAE**. But MAE is a poor guide to value:

![Accuracy vs value](results/fig_accuracy_vs_value.png)

- Adding *independent* noise to actual prices destroys value fast: at an MAE of 24 €/MWh the battery keeps only 25% of perfect foresight (≈ 2,700 €/MW/yr lost per €/MWh between MAE 8 and 16).
- Adding *one level error per day* to actual prices costs almost nothing, even at MAE 47 €/MWh (98%), because arbitrage only depends on price differences within the day.
- Real forecasts sit in between: persistence and seasonal naive have very different MAEs (23.6 vs 35.1) but earn the same. What matters is getting the **intraday shape** right, especially which hours are cheapest and most expensive; a forecast should be judged on that, not on MAE.

Negative prices: LightGBM is not more accurate than persistence in negative-price periods (MAE 20.8 vs 20.1 €/MWh); its gain comes from the rest of the day. Source: [`results/noise_experiment.csv`](results/noise_experiment.csv).

### Measuring the shape of the forecast

Three metrics that ignore the daily level ([`docs/model.md`](docs/model.md)): **shape MAE** (MAE after removing each day's mean), **rank correlation** within the day, and **extreme-period hit rate** (share of the 2 h cheapest and 2 h most expensive actual periods that the forecast also puts there).

| Forecast | MAE | Shape MAE | Rank correlation | Extreme-period hit rate | Share of perfect foresight |
|---|---|---|---|---|---|
| LightGBM | 21.7 | 14.0 | 0.84 | 54% | 79% |
| Persistence (D-1) | 23.6 | 17.5 | 0.76 | 49% | 70% |
| Seasonal naive (D-7) | 35.1 | 18.6 | 0.78 | 46% | 70% |

Daily means, 1,061 days. The shape metrics put persistence and seasonal naive close together, as their revenues are; MAE does not.

Which metric explains the revenue lost on a given day (regret = perfect-foresight revenue − realised revenue)? Spearman correlation over all 5,305 (day, forecast) pairs (five forecasts, including the two load-forecast variants below):

| Metric | vs. regret in € | vs. regret as share of that day's perfect-foresight revenue |
|---|---|---|
| MAE | 0.42 | 0.12 |
| Shape MAE | 0.52 | 0.06 |
| Rank correlation | −0.41 | **−0.62** |
| Extreme-period hit rate | −0.35 | −0.41 |

Regret in euros mostly tracks how volatile the day is (volatile days have large errors and large spreads to lose). Once that is removed, **rank correlation is the best single predictor of how much of the day's value a forecast captures**, and plain MAE says almost nothing. Source: [`results/metric_vs_regret.csv`](results/metric_vs_regret.csv), [`results/forecast_value.csv`](results/forecast_value.csv).

### Does a load forecast help?

Adding a load forecast for day D (value per hour, daily mean, min, max) to LightGBM changes almost nothing:

| Load forecast added | MAE (€/MWh) | Share of perfect foresight | Rolling 48 h (€/MW/yr) |
|---|---|---|---|
| None (main model) | 21.7 | 79.0% | 61,225 |
| ENTSO-E day-ahead total load forecast (due 2 h before gate closure) | 21.9 | 78.9% | 61,135 |
| RTE J-1 forecast (look-ahead sensitivity: RTE updates it during the day) | 21.9 | 79.1% | 61,285 |

Recent prices and the calendar already carry most of the load signal. Source: [`results/forecast_value.csv`](results/forecast_value.csv), [`results/forecast_rolling_value.csv`](results/forecast_rolling_value.csv).

### Forecasts in the rolling horizon

The same forecasts in the 48 h rolling horizon (SOC carried over, terminal value of stored energy; the D+1 half of the window repeats the forecast of D):

| Forecast | Daily, 50% SOC at midnight (€/MW/yr) | Rolling 48 h (€/MW/yr) | Gain | Share of rolling perfect foresight |
|---|---|---|---|---|
| Perfect foresight | 67,043 | 73,844 | +10.1% | 100% |
| **LightGBM** | 52,934 | **61,225** | +15.7% | **83%** |
| Persistence (D-1) | 46,852 | 53,365 | +13.9% | 72% |
| Seasonal naive (D-7) | 46,645 | 53,501 | +14.7% | 72% |

The best tradable setup in this project, LightGBM with a rolling horizon, earns about **61k €/MW/yr** from day-ahead arbitrage over 2024–2026, 83% of the rolling perfect-foresight bound. Check: rolling persistence and perfect foresight reproduce phase 1's rolling results on 1,057 of 1,061 days; the other 4 differ only because the series start and data gaps differ. Source: [`results/forecast_rolling_value.csv`](results/forecast_rolling_value.csv).

## Phase 3 — French capacity expansion in Julia/JuMP (work in progress, v1)

**Julia check.** The phase 1 battery MILP rewritten in JuMP ([`julia/src/battery.jl`](julia/src/battery.jl)) gives the same perfect-foresight revenue as the Pyomo model on all 1,427 days (largest daily difference 0.00005, from CSV rounding). Source: [`results/julia_vs_python_battery.csv`](results/julia_vs_python_battery.csv). A short Python/MATLAB-to-Julia guide is in [`docs/julia_primer.md`](docs/julia_primer.md).

**Model** ([`docs/model.md`](docs/model.md), phase 3; [`julia/src/capacity.jl`](julia/src/capacity.jl)): one zone, 8,784 hours of 2024 demand, wind, solar, nuclear availability and hydro (eCO2mix), least-cost investment in nuclear (life extension of the existing fleet first, then new EPR2), onshore wind, solar PV, CCGT, OCGT and 4 h batteries, with France's cost data from OECD NEA & EPRI, *The Costs of Generating Electricity 2025* (5% discount rate, USD 50/t CO2). Hourly prices are the duals of the energy balance. Each scenario fixes total nuclear capacity.

![System cost and battery value vs nuclear capacity](results/fig_capacity_scenarios.png)

| Nuclear (GW) | Wind (GW) | Gas (GW) | System cost (USD/MWh) | CO2 (Mt) | Mean price (USD/MWh) | Battery value (k USD/MW/yr) | of which scarcity hours |
|---|---|---|---|---|---|---|---|
| 0 | 65.4 | 60.4 | 83.8 | 80.4 | 91.7 | 49 | 85% |
| 30 | 32.7 | 38.1 | 63.2 | 36.6 | 90.5 | 54 | 76% |
| 50 | 1.5 | 25.9 | 50.8 | 15.3 | 77.8 | 88 | 61% |
| **61.4 (least cost)** | 0 | 16.6 | **47.6** | 2.8 | 48.9 | 82 | 70% |
| 80 | 0 | 0.9 | 80.5 | 0.0 | 29.4 | 58 | 99% |

Source: [`results/capacity_scenarios.csv`](results/capacity_scenarios.csv) (14 scenarios). Battery value is the phase 1 battery (1 MW / 2 MWh, daily MILP, perfect foresight, no degradation cost) run as a price-taker on the model's prices.

What v1 says, and what it cannot say yet:
- Keeping the existing fleet (life extension, about 44 USD/MWh in the NEA/EPRI tables) is the cheapest option by far; of the capacities tested, only 60 and 61.4 GW of nuclear stay within 1% of the minimum cost. New EPR2 capacity (about 141 USD/MWh) is never chosen.
- Solar PV and batteries are never built, and wind only replaces nuclear when nuclear is forced down.
- **Most of the battery's value comes from 24 scarcity hours** priced at the 4,000 cap. In a least-cost equilibrium, these are the hours in which a peaker recovers its fixed cost, so the battery value depends directly on the scarcity price and on the peaker cost.
- Large simplifications: no interconnections (France exports a lot), no pumped storage, a linear model without unit commitment, one weather year, and 2024 demand rather than 2035 demand. All of these are next on the list, together with the cross-check against NEA's Posy2.jl.

## Method

- **Model** ([`docs/model.md`](docs/model.md)): maximise price × (discharge − charge) × Δt minus a linear degradation cost, subject to power, SOC and energy-balance constraints; a binary variable forbids simultaneous charge and discharge (MILP). Pyomo + HiGHS (relative MIP gap 1e-7).
- **Time**: delivery days in Europe/Paris; 23/24/25-hour DST days handled; hourly periods until 2025-09-30 and 15-minute periods from 2025-10-01 (SDAC go-live).
- **Strategies**, all scheduled first and then settled at actual day-ahead prices:
  1. *Perfect foresight*: schedules on the actual prices of day D (upper bound; not feasible in practice).
  2. *Persistence MILP*: optimal schedule on D-1 prices at the same clock time.
  3. *Greedy heuristic*: pairs the cheapest and most expensive forecast periods in order of spread, full capacity, SOC-feasible by construction (no optimiser).
  4. *Half-capacity rule*: charges in the cheapest and discharges in the most expensive forecast periods, moving half the capacity once per day.
- **Rolling horizon**: at each gate closure, optimise a window of D and D+1 from the SOC planned for the end of D-1, with stored energy at the end of the window valued at η_d × mean forecast price − degradation cost; execute D only.
- **Information set**: day-ahead gate closure is D-1 12:00 CET/CEST. Every input a non-oracle strategy uses must have been published before that time; the backtest raises an error otherwise and a test enforces it. Day-ahead prices for day X are treated as public at 13:00 on X-1 (final results are due at 12:57).

## Assumptions and limitations

All sources are in [`docs/assumptions.md`](docs/assumptions.md).

- **Price-taker** in the main results: a single 1 MW battery does not move prices. A fleet the size of today's French batteries would earn about 20–35% less per MW from day-ahead arbitrage (see the price-taker check above).
- **Day-ahead only**: no aFRR, FCR, intraday or capacity-mechanism revenue, which make up most of a real French battery's income; no grid fees or taxes.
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
python scripts/estimate_price_impact.py  # results/price_impact_*.csv (about 10 min)
python scripts/run_forecast.py         # data/processed/forecasts.csv, results/forecast_accuracy.csv
python scripts/run_forecast_backtest.py  # results/forecast_*.csv, noise_experiment.csv, metric_vs_regret.csv (about 7 min)
python scripts/compare_price_sources.py  # results/price_source_check.csv (needs ENTSOE_API_KEY in .env)
python scripts/export_prices.py        # data/processed/day_ahead_prices.csv (input for Julia)
python scripts/prepare_system_data.py --year 2024  # data/processed/system_2024.csv
julia --project=julia -e "using Pkg; Pkg.instantiate()"
julia --project=julia julia/test/runtests.jl
julia --project=julia julia/scripts/compare_battery.jl  # results/julia_vs_python_battery.csv
julia --project=julia julia/scripts/run_scenarios.jl    # results/capacity_scenarios.csv (about 10 min)
python scripts/make_figures.py         # results/fig_*.png
```

Raw data is downloaded on first run and cached in `data/raw/` (not committed).

## Data

Day-ahead prices for the FR bidding zone from the [Energy-Charts API](https://api.energy-charts.info/) (Fraunhofer ISE), licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); the API attributes the data to Bundesnetzagentur | SMARD.de. National load, wind and solar from RTE [eCO2mix](https://odre.opendatasoft.com/explore/dataset/eco2mix-national-cons-def/) via the ODRÉ open-data platform. Load forecasts, neighbour prices, cross-border schedules and offshore wind from the [ENTSO-E Transparency Platform](https://transparency.entsoe.eu/). Prices for 2026-11-21 are missing in both price sources, so that day and the next are excluded.

## Author

Tianzhao Wu

## License

MIT — see [LICENSE](LICENSE).
