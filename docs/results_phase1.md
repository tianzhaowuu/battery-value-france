# Phase 1 — Day-ahead arbitrage backtest: detailed results

## Method

- **Model** ([`docs/model.md`](model.md)): maximise price × (discharge − charge) × Δt minus a linear degradation cost, subject to power, SOC and energy-balance constraints; a binary variable forbids simultaneous charge and discharge (MILP). Pyomo + HiGHS (relative MIP gap 1e-7).
- **Time**: delivery days in Europe/Paris; 23/24/25-hour DST days handled; hourly periods until 2025-09-30 and 15-minute periods from 2025-10-01 (SDAC go-live).
- **Strategies**, all scheduled first and then settled at actual day-ahead prices:
  1. *Perfect foresight*: schedules on the actual prices of day D (upper bound; not feasible in practice).
  2. *Persistence MILP*: optimal schedule on D-1 prices at the same clock time.
  3. *Greedy heuristic*: pairs the cheapest and most expensive forecast periods in order of spread, full capacity, SOC-feasible by construction (no optimiser).
  4. *Half-capacity rule*: charges in the cheapest and discharges in the most expensive forecast periods, moving half the capacity once per day.
- **Rolling horizon**: at each gate closure, optimise a window of D and D+1 from the SOC planned for the end of D-1, with stored energy at the end of the window valued at η_d × mean forecast price − degradation cost; execute D only.
- **Information set**: day-ahead gate closure is D-1 12:00 CET/CEST. Every input a non-oracle strategy uses must have been published before that time; the backtest raises an error otherwise and a test enforces it. Day-ahead prices for day X are treated as public at 13:00 on X-1 (final results are due at 12:57).

## Results

Settled revenue per MW and year, net of degradation cost, each day optimised separately with SOC fixed at 50% at midnight. 2026 covers January–November (two days excluded for missing data) and is annualised by days covered.

| Year | Perfect foresight | Persistence MILP | Greedy heuristic | Half-capacity rule | Negative-price share of PF revenue |
|---|---|---|---|---|---|
| 2023 | 47,034 | 33,141 (70%) | 33,240 (71%) | 15,706 (33%) | 1.2% |
| 2024 | 44,891 | 29,103 (65%) | 29,167 (65%) | 15,143 (34%) | 4.4% |
| 2025 | 58,539 | 40,236 (69%) | 40,469 (69%) | 20,946 (36%) | 3.6% |
| 2026 | 100,772 | 73,252 (73%) | 73,290 (73%) | 36,444 (36%) | 4.4% |

€/MW/yr; percentages are shares of perfect foresight. Source: [`results/backtest_by_year.csv`](../results/backtest_by_year.csv); monthly values in [`results/backtest_by_month.csv`](../results/backtest_by_month.csv).

**The greedy heuristic matches the MILP.** On the same D-1 forecast, a simple greedy pairing of cheap and expensive periods earns as much as the optimal MILP schedule (within 1%, and in every year slightly more once settled at actual prices). With a naive forecast, the bottleneck is the forecast, not the optimiser. The half-capacity rule is much weaker because it only moves 1 MWh per day.

![Monthly revenue](../results/fig_monthly_revenue.png)

### Rolling horizon vs. fixed midnight SOC

Optimising D and D+1 together at each gate closure, carrying SOC across days and valuing energy left at the end of the window, instead of forcing 50% SOC at every midnight:

| Year | Perfect foresight: daily → rolling | Persistence: daily → rolling |
|---|---|---|
| 2023 | 47,034 → 53,671 (+14%) | 33,141 → 39,061 (+18%) |
| 2024 | 44,891 → 51,534 (+15%) | 29,103 → 35,345 (+21%) |
| 2025 | 58,539 → 65,653 (+12%) | 40,236 → 47,000 (+17%) |
| 2026 | 100,772 → 107,671 (+7%) | 73,252 → 79,738 (+9%) |

The fixed 50% at midnight is a binding constraint; a likely reason is that energy bought cheaply in the afternoon or evening can be worth more the next morning than before midnight (not yet analysed in detail). The persistence strategy still passes the information-set check, because its forecast for D+1 also uses only D-1 prices. Source: [`results/rolling_vs_daily_by_year.csv`](../results/rolling_vs_daily_by_year.csv).

### Value of 15-minute resolution

Since 2025-10-01 the day-ahead market clears in 15-minute periods. Scheduling on 15-min prices vs. on hourly averages (constant power within the hour), both settled at actual 15-min prices, 2025-10-01 to 2026-11-30 (424 days):

| | Hourly schedule | 15-min schedule | Gain |
|---|---|---|---|
| Perfect foresight | 77,361 €/MW/yr | 91,323 €/MW/yr | **+18%** |
| Persistence | 61,178 €/MW/yr | 64,597 €/MW/yr | +5.6% |

Most of the theoretical 15-minute value is lost with a naive forecast: D-1 prices do not predict which quarter-hours within an hour will be cheap. Source: [`results/resolution_summary.csv`](../results/resolution_summary.csv).

![Example day](../results/fig_typical_day.png)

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

€/MW/yr, perfect foresight. If the whole current fleet did only day-ahead arbitrage, each MW would earn roughly a third less than the price-taker figure, and the 14 GW connection queue reported by RTE would compress spreads much further. This is a rough, reduced-form estimate: one linear slope for all hours, prices that already include today's batteries, and no reaction from neighbours, hydro or demand beyond what the historical relation captures. Method in [`docs/model.md`](model.md) (extension D); source: [`results/price_impact_fleet.csv`](../results/price_impact_fleet.csv), [`results/price_impact_slope.csv`](../results/price_impact_slope.csv).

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

### Adding aFRR capacity (extension E)

The same battery can also sell aFRR capacity to RTE in the daily auction, upward and downward, at the prices published on ENTSO-E (June 2024 onwards). Each day the model chooses how much power to keep for aFRR and how much to use for day-ahead arbitrage, with enough stored energy to sustain full activation for $H$ hours ([`docs/model.md`](model.md), extension E). In the base case $H$ follows RTE's programming rules: 2 h until 26 January 2026 and 1.25 h after, when the programming step went from one hour to 15 minutes ([`assumptions.md`](assumptions.md)). Activation energy is not paid or modelled, and the battery is a price-taker in the auction.

| Year | Day-ahead only | **Day-ahead + aFRR, RTE rules**: total (day-ahead / aFRR) | $H$ = 0.5 h | $H$ = 1 h | $H$ = 2 h |
|---|---|---|---|---|---|
| 2024 (from 18 June) | 37,214 | **284,318** (21,880 / 262,438) | 560,285 | 560,328 | 284,318 |
| 2025 | 40,236 | **272,875** (30,150 / 242,724) | 476,025 | 470,665 | 272,875 |
| 2026 (Jan–Nov) | 73,252 | **328,089** (41,075 / 287,014) | 389,449 | 372,296 | 268,748 |

€/MW/yr, persistence (D-1 day-ahead and aFRR prices as forecasts, settled at actual prices), annualised by days covered (195, 365 and 332 days). Perfect foresight is only 0–13% higher, because aFRR prices change slowly from one day to the next. Source: [`results/afrr_by_year.csv`](../results/afrr_by_year.csv), [`results/afrr_daily.csv`](../results/afrr_daily.csv); prices in [`results/afrr_inputs.csv`](../results/afrr_inputs.csv).

- **For the first MW, a battery that also sells aFRR capacity earns 4.5 to 7.6 times its day-ahead-only revenue under RTE's rules** (3.7 to 15 times across all holding times). Upward and downward capacity averaged 30 and 24 EUR/MW/h in 2025, so holding ±1 MW all year pays far more than the spreads a 2-hour battery can trade.
- **The battery gives up some day-ahead arbitrage to do it.** With $H$ = 2 h (the rules until January 2026), a 2 MWh battery can hold only about ±0.5 MW and keeps trading with the rest. With 1.25 h (from 27 January 2026) it holds more: about +0.7 / −0.6 MW on average over 2026. With $H$ = 1 h it could hold ±1 MW and would stop trading almost entirely.
- **$H$ matters as much as the prices.** The shift to 15-minute programming steps in January 2026 is worth a lot to a battery: in 2026 the base case earns 287k from aFRR capacity, against 212k if $H$ had stayed at 2 h. Modo Energy's benchmark for the twelve months to autumn 2026 (via Solmeria, above) is 192 k€/MW of aFRR capacity revenue, about a third lower. Real batteries lose revenue to availability, aggregator fees, rejected bids and, since January 2026, the ban on symmetric bids, none of which this model has; the benchmark also covers a different twelve months.
- **These are the values for one MW, not for the fleet.** RTE buys 660–870 MW in each direction, and the French fleet (about 1.6 GW) already exceeds that. The aFRR price has fallen as batteries arrived: from 42 EUR/MW/h upward in September 2024 to 10 in November 2026.

### Sensitivity (one parameter at a time, 2023-01 to 2026-11, €/MW/yr)

| Parameter | Values | Perfect foresight | Persistence |
|---|---|---|---|
| Duration | 1 h / **2 h** / 4 h | 36,024 / **61,929** / 94,570 | 23,294 / **43,252** / 68,988 |
| Round-trip efficiency | 85% / **90%** / 95% | 55,600 / **61,929** / 68,851 | 37,284 / **43,252** / 49,806 |
| Degradation cost (€/MWh throughput) | 0 / 2 / **4** / 8 | 75,123 / 68,124 / **61,929** / 51,416 | 55,851 / 49,091 / **43,252** / 33,557 |

Base case in bold. Source: [`results/sensitivity.csv`](../results/sensitivity.csv).

### LP relaxation vs. MILP at negative prices

Without a binary variable, the LP can charge and discharge in the same period and "burn" energy through efficiency losses, which pays when prices are negative. With zero degradation cost the LP does this in 82–1,158 periods per year and overstates revenue by 0.05–0.24%. With the base-case degradation cost of 4 €/MWh, burning 0.1 MWh of net grid energy costs 1.9 MWh of throughput and only pays at deeply negative prices: it never happens in 2023–2025 and appears on 4 days in 2026 (34 periods, +0.07%). Source: [`results/lp_vs_milp_by_year.csv`](../results/lp_vs_milp_by_year.csv).

[Back to the README](../README.md)
