# CV lines

Short versions of the project for a CV or a cover letter. Every number is in the README or in `results/`.

## One line

**What is a battery worth in France?** Open-source study (Python/Pyomo, Julia/JuMP) of battery value on the French power market, from day-ahead trading backtests to 2035 least-cost capacity scenarios cross-checked with OECD NEA's Posy2.jl. github.com/tianzhaowuu/battery-value-france

## Three to four bullets

- Built a MILP backtest (Pyomo, HiGHS) of a 1 MW / 2 MWh battery on French day-ahead prices, 2023–2026, hourly and 15-minute, with a tested gate-closure information set: €45–59k/MW/yr with perfect foresight, about 70% reachable with information available at gate closure, +7–21% from a rolling 48-hour horizon.
- Showed that a price forecast's value comes from the intraday shape, not its MAE: a LightGBM forecast raised captured value from 70% to 79% of perfect foresight (83% with the rolling horizon), and within-day rank correlation explained lost value (ρ = −0.62) where MAE did not (0.12).
- Wrote an hourly least-cost capacity expansion model of France in 2035 in Julia/JuMP (OECD NEA/EPRI 2025 costs, three weather years, trade with five neighbours whose prices react to French flows, estimated from ENTSO-E data); matched NEA's Posy2.jl to within 2 × 10⁻⁶ and traced a 0.2–0.4% difference to its flow-pricing convention. Showed that batteries enter the least-cost mix only for reserve, once the requirement exceeds what hydro can hold (3 GW or more each way).
- Added aFRR capacity to the battery MILP using ENTSO-E auction prices: for the first MW it multiplies revenue by 4.5–7.6 over day-ahead arbitrage alone, with the holding time derived from RTE's programming rules, with a market of under 1 GW already saturating.
- Estimated how a battery fleet compresses the spreads it trades on: today's 1.6 GW of French batteries would earn about a third less per MW from day-ahead arbitrage than a single price-taker.

## If space is short

- Battery arbitrage MILP backtest and ML price forecasting on French day-ahead data (Python, Pyomo, LightGBM); forecast value depends on intraday shape, not MAE.
- Hourly least-cost capacity expansion model of France 2035 in Julia/JuMP, validated against OECD NEA's Posy2.jl.

## Skills shown

Optimisation (LP/MILP, duals as prices, rolling horizon), Pyomo, JuMP, HiGHS, Python (pandas, LightGBM, pytest), Julia, ENTSO-E and RTE data, energy-market design (day-ahead, 15-minute SDAC, balancing reserves), reproducible research (tests, CI, sourced assumptions).
