# What is a battery worth in France?

*From day-ahead trading backtests to 2035 power-mix scenarios.*

A 1 MW / 2 MWh battery trading only on the French day-ahead market, 2023 to November 2025:

| | 2024 (full year) |
|---|---|
| **Upper bound** (perfect foresight) | **€45.0k per MW** |
| **Share reachable with information available at gate closure** (D-1 prices as forecast) | **65%** (70% in 2023 and in Jan–Nov 2025) |
| **Revenue earned in negative-price periods** (perfect foresight) | **4.4%** (1.2% in 2023) |

![Cumulative revenue by strategy](results/fig_cumulative_revenue.png)

> Phase 1 of 3 is complete (day-ahead arbitrage backtest). Phase 2 (price forecasting and the value of forecast accuracy) and phase 3 (French capacity expansion in Julia/JuMP, cross-checked with NEA's Posy2.jl) are in progress.

## Results

Settled revenue per MW, net of degradation cost. 2025 covers January–November and is annualised by days covered.

| Year | Perfect foresight (€/MW/yr) | Persistence (€/MW/yr, % of PF) | Rule-based (€/MW/yr, % of PF) | PF cycles/day |
|---|---|---|---|---|
| 2023 | 47,034 | 33,142 (70%) | 15,706 (33%) | 1.74 |
| 2024 | 44,891 | 29,103 (65%) | 15,143 (34%) | 1.76 |
| 2025 | 60,690 | 42,674 (70%) | 22,218 (37%) | 1.94 |

Source: [`results/backtest_by_year.csv`](results/backtest_by_year.csv). Monthly values: [`results/backtest_by_month.csv`](results/backtest_by_month.csv).

![Monthly revenue](results/fig_monthly_revenue.png)

![Example day](results/fig_typical_day.png)

### Sensitivity (one parameter at a time, 2023-01 to 2025-11, €/MW/yr)

| Parameter | Values | Perfect foresight | Persistence |
|---|---|---|---|
| Duration | 1 h / **2 h** / 4 h | 28,766 / **50,583** / 76,520 | 18,749 / **34,745** / 53,915 |
| Round-trip efficiency | 85% / **90%** / 95% | 44,954 / **50,583** / 56,675 | 29,272 / **34,745** / 40,630 |
| Degradation cost (€/MWh throughput) | 0 / 2 / **4** / 8 | 63,131 / 56,489 / **50,583** / 40,564 | 47,061 / 40,458 / **34,745** / 25,216 |

Base case in bold. Source: [`results/sensitivity.csv`](results/sensitivity.csv).

### LP relaxation vs. MILP at negative prices

Without a binary variable, the LP can charge and discharge in the same period and "burn" energy through efficiency losses, which pays when prices are negative. With zero degradation cost the LP does this in 82–316 periods per year and overstates revenue by 0.05–0.24%. With the base-case degradation cost of 4 €/MWh it never happens on 2023–2025 data: burning 0.1 MWh of net grid energy costs 1.9 MWh of throughput, which only pays below roughly −76 €/MWh. Source: [`results/lp_vs_milp_by_year.csv`](results/lp_vs_milp_by_year.csv).

## Method

- **Model** ([`docs/model.md`](docs/model.md)): one optimisation per delivery day, maximising price × (discharge − charge) × Δt minus a linear degradation cost; SOC fixed at 50% at the start and end of each day. MILP with a binary to forbid simultaneous charge and discharge. Pyomo + HiGHS.
- **Time**: delivery days in Europe/Paris; 23/24/25-hour DST days handled; hourly periods until 2025-09-30 and 15-minute periods from 2025-10-01 (SDAC go-live).
- **Strategies**, all scheduled first and then settled at actual day-ahead prices:
  1. *Perfect foresight*: schedules on the actual prices of day D (upper bound; not feasible in practice).
  2. *Persistence*: schedules on D-1 prices at the same clock time.
  3. *Rule-based*: charges in the cheapest and discharges in the most expensive forecast (D-1) periods, moving half the capacity once per day.
- **Information set**: day-ahead gate closure is D-1 12:00 CET/CEST. Every input a non-oracle strategy uses must have been published before that time; the backtest raises an error otherwise and a test enforces it. Day-ahead prices for day X are treated as public at 13:00 on X-1 (final results are due at 12:57).

## Assumptions and limitations

All sources are in [`docs/assumptions.md`](docs/assumptions.md).

- Price-taker; day-ahead market only (no intraday, balancing or reserve revenue); no grid fees or taxes.
- Degradation cost 4 €/MWh of charge + discharge throughput, after Schaurecker et al., *Applied Energy* (2026), [arXiv:2504.06932](https://arxiv.org/abs/2504.06932).
- Round-trip efficiency 90%, SOC limits 0–100%, no daily cycle cap.
- Fixed 50% SOC at midnight understates value slightly (no energy carried across days).
- The rule-based baseline only moves half the capacity per day, so that it can never breach SOC limits; it is a deliberately simple benchmark.
- Prices currently come from the Energy-Charts API (Fraunhofer ISE); ENTSO-E Transparency Platform is the intended primary source.

## Reproduce

```powershell
conda env create -f environment.yml
conda activate bvf
pip install -e .
pytest
python scripts/run_backtest.py       # results/backtest_*.csv
python scripts/compare_lp_milp.py    # results/lp_vs_milp_by_year.csv
python scripts/run_sensitivity.py    # results/sensitivity.csv
python scripts/make_figures.py       # results/fig_*.png
```

Raw data is downloaded on first run and cached in `data/raw/` (not committed).

## Data

Day-ahead prices for the FR bidding zone from the [Energy-Charts API](https://api.energy-charts.info/) (Fraunhofer ISE), licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); the API attributes the data to Bundesnetzagentur | SMARD.de.

## Author

Tianzhao Wu

## License

MIT — see [LICENSE](LICENSE).
