# What is a battery worth in France?

*From day-ahead trading backtests to 2035 power-mix scenarios.*

A 1 MW / 2 MWh battery trading only on the French day-ahead market, January 2023 to November 2026:

| | 2025 (latest full year) |
|---|---|
| **Upper bound** (perfect foresight) | **€58.5k per MW** |
| **Share reachable with information available at gate closure** (D-1 prices as forecast) | **69%** (65–73% in 2023–2026) |
| **Extra revenue from carrying energy across midnight** (rolling 48 h horizon vs. fixed 50% SOC, D-1 prices) | **+17%** |

![Cumulative revenue by strategy](results/fig_cumulative_revenue.png)

> Phase 1 of 3 is complete (day-ahead arbitrage backtest). Phase 2 (price forecasting and the value of forecast accuracy) and phase 3 (French capacity expansion in Julia/JuMP, cross-checked with NEA's Posy2.jl) are in progress.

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

### Sensitivity (one parameter at a time, 2023-01 to 2026-11, €/MW/yr)

| Parameter | Values | Perfect foresight | Persistence |
|---|---|---|---|
| Duration | 1 h / **2 h** / 4 h | 36,024 / **61,929** / 94,570 | 23,294 / **43,252** / 68,988 |
| Round-trip efficiency | 85% / **90%** / 95% | 55,600 / **61,929** / 68,851 | 37,284 / **43,252** / 49,806 |
| Degradation cost (€/MWh throughput) | 0 / 2 / **4** / 8 | 75,123 / 68,124 / **61,929** / 51,416 | 55,851 / 49,091 / **43,252** / 33,557 |

Base case in bold. Source: [`results/sensitivity.csv`](results/sensitivity.csv).

### LP relaxation vs. MILP at negative prices

Without a binary variable, the LP can charge and discharge in the same period and "burn" energy through efficiency losses, which pays when prices are negative. With zero degradation cost the LP does this in 82–1,158 periods per year and overstates revenue by 0.05–0.24%. With the base-case degradation cost of 4 €/MWh, burning 0.1 MWh of net grid energy costs 1.9 MWh of throughput and only pays at deeply negative prices: it never happens in 2023–2025 and appears on 4 days in 2026 (34 periods, +0.07%). Source: [`results/lp_vs_milp_by_year.csv`](results/lp_vs_milp_by_year.csv).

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

- Price-taker; day-ahead market only (no intraday, balancing or reserve revenue); no grid fees or taxes.
- Degradation cost 4 €/MWh of charge + discharge throughput, after Schaurecker et al., *Applied Energy* (2026), [arXiv:2504.06932](https://arxiv.org/abs/2504.06932).
- Round-trip efficiency 90%, SOC limits 0–100%, no daily cycle cap.
- The rolling-horizon terminal value is a simple heuristic; a different choice would shift the rolling results somewhat.
- Persistence is a deliberately naive forecast; phase 2 replaces it with a machine-learning forecast.
- Prices currently come from the Energy-Charts API (Fraunhofer ISE); ENTSO-E Transparency Platform is the intended primary source.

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
python scripts/make_figures.py         # results/fig_*.png
```

Raw data is downloaded on first run and cached in `data/raw/` (not committed).

## Data

Day-ahead prices for the FR bidding zone from the [Energy-Charts API](https://api.energy-charts.info/) (Fraunhofer ISE), licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); the API attributes the data to Bundesnetzagentur | SMARD.de. Prices for 2026-11-21 are missing in the source, so that day and the next are excluded.

## Author

Tianzhao Wu

## License

MIT — see [LICENSE](LICENSE).
