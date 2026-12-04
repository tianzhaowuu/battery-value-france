# Interview notes

Likely questions about this project and short answers. Numbers come from the README, `docs/results_phase*.md` and `results/`.

## Phase 1 — Backtest

**Why a MILP and not an LP?**
Without a binary, the LP can charge and discharge in the same period and burn energy through efficiency losses, which pays at negative prices. With zero degradation cost this happens in 82–1,158 periods a year and overstates revenue by 0.05–0.24%. With a 4 €/MWh degradation cost it almost disappears (4 days in 2026). So the LP is a close bound, and the MILP is the honest schedule.

**How do you avoid look-ahead bias?**
Every non-oracle strategy may only use data published before day-ahead gate closure (D-1 12:00 Paris time). Day-ahead prices for day X count as public from 13:00 on X-1. The backtest raises an error if an input is too recent, and a test checks it.

**Why does a greedy heuristic do as well as the MILP?**
Both use the same naive forecast (D-1 prices). The forecast error is much larger than the gap between a good and an optimal schedule on that forecast. The bottleneck is the forecast, not the optimiser.

**Why does the rolling horizon add 7–21%?**
Forcing 50% state of charge at every midnight is a binding constraint. With a 48-hour window and a value on energy left at the end, the battery can carry cheap energy from the evening into the next morning. The terminal value is a simple heuristic (efficiency × mean forecast price − degradation), so the exact gain depends on it.

**15-minute prices add 18% with perfect foresight. Why only 6% with persistence?**
D-1 prices do not predict which quarter-hours within an hour will be cheap. The extra value of 15-minute resolution needs a forecast of the within-hour shape.

**Does one battery move the price?**
Not 1 MW. For a fleet, I estimated how the day-ahead price moves with residual load within a day (≈ 5.3 €/MWh per GW, day fixed effects). Then I solved the competitive equilibrium of a fleet of identical batteries. At 1.6 GW, the French fleet at end-2025, each MW earns 66–70% of the price-taker value. The estimate is reduced-form: one linear slope, and prices that already include today's batteries.

**Is day-ahead arbitrage how batteries make money in France?**
Mostly not. A market benchmark reported by Solmeria (2026) puts aFRR capacity and energy at about 75% of a 2-hour battery's gross revenue and day-ahead at about 16%. This project models the day-ahead part. Reserve markets are small (about 750 MW of aFRR need), so they saturate first as the fleet grows.

**So what is aFRR worth in your model?**
I added aFRR capacity to the daily MILP: upward and downward reserve as variables, power headroom around the day-ahead position, and enough stored energy to sustain full activation for H hours. With ENTSO-E prices and D-1 prices as forecasts, the battery earns 270–330k €/MW/yr, 4.5 to 7.6 times its day-ahead-only revenue. The answer depends on H. RTE's rules give no fixed duration: a battery can only correct its charge through a new schedule, which takes effect after the 60-minute neutralisation delay and the next programming step. That gives 2 h until January 2026 and 1.25 h after the move to 15-minute steps. The model's 2026 aFRR capacity revenue (287k) is a third above a market benchmark (192k), because it ignores availability, fees and rejected bids. It is the value of the first MW: RTE buys under 1 GW each way, and prices fell from 42 to 10 EUR/MW/h upward between September 2024 and November 2026.

**How did you know the units of the ENTSO-E aFRR price?**
The document gives none. The raw series dropped by a factor of 2 to 3 exactly when the market time unit went from 30 to 15 minutes on 1 January 2025. That only makes sense if the price is per MW and per time unit. Converted to EUR/MW/h, the series is smooth, and January 2026 matches a published figure.

## Phase 2 — Forecasting

**Which features, and why not load or wind forecasts?**
Only past prices and calendar features, all known before gate closure. I left out load, wind and solar forecasts until their publication times were verified. A verified ENTSO-E load forecast, tested later, changed almost nothing (79.0% → 78.9% of perfect foresight).

**Why is MAE a bad metric here?**
Arbitrage depends on price differences within a day, not on the level. In the noise experiment, a constant daily error with MAE 47 €/MWh kept 98% of the value, while independent noise with MAE 24 kept 25%. Persistence and seasonal naive have MAEs of 23.6 and 35.1 but earn the same.

**What would you use instead?**
Within-day rank correlation. Over 5,305 day-forecast pairs, it has a Spearman correlation of −0.62 with the share of the day's value lost; MAE has 0.12. For training, a loss on the intraday shape, or direct decision-focused learning, would be the next step.

**Expanding window, monthly retrain: why?**
It mimics what a trader could have done: train on everything before the month, forecast the month, never look ahead.

## Phase 3 — Capacity expansion

**What does the model do?**
It minimises annualised investment plus hourly operating cost for France over a full weather year (8,760 hours). Candidate technologies: nuclear (life extension of the existing fleet, then new EPR2), onshore and offshore wind, solar, CCGT, OCGT, and batteries with power and energy sized separately. It also has existing hydro and pumped storage, and trade with five neighbours. It is an LP in JuMP, solved with HiGHS.

**Where do the prices come from?**
They are the duals of the hourly energy balance: the cost of serving one more MWh in that hour. I then run the phase 1 battery as a price-taker on those prices to value it.

**Why is no battery built?**
With the NREL power/energy split, a 2-hour battery costs about 134k USD/MW/yr in these inputs. It earns 24–41k from energy arbitrage when France can trade, because neighbours smooth the peaks. Without trade there are scarcity hours at the price cap, and the value rises to 48–73k, still well short of its cost. Reserves are not in the model, and that is where real batteries earn most.

**What happens if the system needs reserve?**
I added an hourly upward and downward reserve requirement. Batteries, pumped storage, lakes, and nuclear or gas plants that are already running can provide it. At today's size (about 1 GW each way), lakes and pumped storage cover it, and still no battery is built. At 3 GW, 0.3 to 1.6 GW of one-hour batteries are built; at 6 GW, 3.3 to 4.7 GW. They are sized for reserve, not arbitrage. The reserve price in the model is only 4 to 7 USD/MW/h on average, far below the real French auction, because the model has perfect foresight and no unit commitment or ramping limits, and treats all hydro headroom as usable.

**Why is the existing nuclear fleet least cost, and how robust is that?**
Life extension is much cheaper than new build: new EPR2 comes in at about 141 USD/MWh. Below 61.4 GW the system replaces nuclear with wind plus gas backup, which costs more. The same result holds in all seven settings: three weather years and three neighbour responses. 60 GW costs 0.9–1.5% more.

**How did you model trade?**
France trades with BE, DE-LU, CH, IT-North and ES up to the largest scheduled exchange seen on each border. Neighbour prices follow p = p_obs − s (n − n_obs): selling more than history lowers their price, and buying more raises it. The integral is linearised with four steps on each side. The slope s comes from a within-day regression of each neighbour's price on its residual load, using ENTSO-E forecasts with day fixed effects. That is an upper bound, because neighbours also trade with each other, so I report 0, half and the full estimate.

**What did the slope change?**
Between the price-taker case and the full slope, imports halve (104 → 52 TWh), about 17 GW more onshore wind is built, and cost rises from 43.2 to 46.5 USD/MWh. A price-taker France uses its neighbours as an unlimited battery, which flatters the system. Limit: because the curve is anchored at observed flows, it also penalises deviations from history.

**How did you validate the model?**
I rebuilt the same system with OECD NEA's Posy2.jl and compared four nuclear levels. At first my model was 0.2–0.4% cheaper, but only with trade. The cause: Nosy, the layer under Posy2, treats a flow as linear between hourly steps, so it prices a flow at the average of two neighbouring hourly prices. With that convention my model matches Posy2 to within 2 × 10⁻⁶.

**What went wrong along the way?**
- Up to v2, neighbour prices in EUR were used as if they were USD, while all costs are in USD. v3 converts them at the ECB annual rate.
- ENTSO-E has no French offshore wind data from January to mid-June 2023. Those hours are filled from national wind.
- A December offshore query failed in entsoe-py, so it now runs in two halves.

**What are the main limits?**
One zone with no internal grid. No unit commitment or ramping. No reserves. Demand for 2035 keeps each weather year's shape. The neighbour response is linear and estimated, not modelled with their own systems. Three weather years only.

## What would you do next?

1. Add activation energy and availability, and model the fleet's effect on aFRR prices.
2. Add unit commitment and ramping limits, so that the model prices reserve closer to the real auction.
3. Model the neighbours as their own zones instead of a price curve.
4. Speed up the capacity runs (representative days or warm starts) to allow more weather years.
