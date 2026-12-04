# Phase 3 — French capacity expansion in Julia/JuMP: detailed results

**Julia check.** The phase 1 battery MILP rewritten in JuMP ([`julia/src/battery.jl`](../julia/src/battery.jl)) gives the same perfect-foresight revenue as the Pyomo model on all 1,427 days (largest daily difference 0.00005, from CSV rounding). Source: [`results/julia_vs_python_battery.csv`](../results/julia_vs_python_battery.csv). A short Python/MATLAB-to-Julia guide is in [`docs/julia_primer.md`](julia_primer.md).

**Model** ([`docs/model.md`](model.md), phase 3; [`julia/src/capacity.jl`](../julia/src/capacity.jl)): one zone, one year of hourly weather (demand shape, wind, solar, offshore wind, nuclear availability, hydro), least-cost investment in nuclear (life extension of the existing 61.4 GW first, then new EPR2), onshore and offshore wind, solar PV, CCGT, OCGT and batteries whose power (MW) and energy (MWh) are sized separately. Costs are France's rows of OECD NEA & EPRI, *The Costs of Generating Electricity 2025* (5% discount rate, USD 50/t CO2); the battery cost is split between power and energy with NREL's 2025 figures. The model also has:
- **2035 demand**: the weather year's hourly profile scaled to 580 TWh (RTE, Bilan prévisionnel 2025, "décarbonation rapide").
- **Interconnections**: France trades with BE, DE-LU, CH, IT-North and ES up to the largest scheduled exchange seen on each border in the weather year; flows with GB are fixed at their observed values. Neighbour prices are the observed day-ahead prices, converted from EUR to USD at the ECB annual average rate.
- **Neighbours that react (v3)**: the price France gets on a border falls as France exports more than it did historically and rises as it imports more, $p = p_{\text{obs}} - s\,(n - n_{\text{obs}})$. The slope $s$ is estimated from 2024 ENTSO-E data as the within-day response of each neighbour's price to its residual load: 18 EUR/MWh per GW for Belgium, 15 for Switzerland, 5 for IT-North, 4 for Spain and 3 for Germany-Luxembourg ([`results/neighbour_price_slopes.csv`](../results/neighbour_price_slopes.csv)). This is an upper bound (neighbours also trade with each other), so results are shown for $s = 0$ (price-taker), half the estimate and the estimate. The curve is linearised with four steps on each side.
- **Existing pumped storage**: 5.06 GW, with a reservoir and round trip inferred from that year's eCO2mix pumping and turbining schedule.
- **Weather years (v3)**: 2023, 2024 and 2025, each with its own demand shape, capacity factors, nuclear availability, hydro, neighbour prices and border flows. Years before 2023 are left out because ENTSO-E has no French offshore wind data for them and 2022 was the energy crisis.

Hourly prices are the duals of the energy balance. Each scenario fixes total nuclear capacity.

![System cost and battery value vs nuclear capacity](../results/fig_capacity_scenarios.png)

Main case, 2035 demand with trade, 2024 weather, neighbour slope at the estimate:

| Nuclear (GW) | Onshore wind (GW) | Gas (GW) | System cost net of trade (USD/MWh) | CO2 (Mt) | Net exports (TWh) | Mean price (USD/MWh) | Battery value (k USD/MW/yr) | of which scarcity hours |
|---|---|---|---|---|---|---|---|---|
| 0 | 112.4 | 57.5 | 77.3 | 119.1 | 52.0 | 91.2 | 36 | 58% |
| 20 | 93.1 | 42.6 | 67.0 | 87.6 | 49.5 | 90.7 | 29 | 43% |
| 40 | 70.9 | 28.8 | 56.9 | 58.5 | 48.6 | 89.8 | 28 | 29% |
| 50 | 58.9 | 22.4 | 52.0 | 44.9 | 49.3 | 88.8 | 26 | 17% |
| 60 | 46.6 | 16.1 | 47.2 | 31.8 | 50.7 | 87.6 | 25 | 0% |
| **61.4 (least cost)** | 44.8 | 15.3 | **46.5** | 30.2 | 51.1 | 87.4 | 25 | 0% |
| 70 | 34.3 | 10.3 | 53.2 | 19.8 | 54.1 | 86.2 | 27 | 0% |
| 80 | 21.7 | 4.8 | 61.1 | 8.6 | 58.8 | 84.5 | 30 | 0% |

Is it robust? The same 2035 system with other weather years and neighbour slopes, at the least-cost 61.4 GW of nuclear:

| Weather year | Neighbour slope | Onshore wind (GW) | Solar PV (GW) | Gas (GW) | System cost (USD/MWh) | Exports / imports (TWh) | Battery value (k USD/MW/yr) | 60 GW instead costs |
|---|---|---|---|---|---|---|---|---|
| 2024 | 0 (price-taker) | 27.7 | 0 | 16.1 | 43.2 | 110 / 104 | 39 | +1.4% |
| 2024 | half | 40.1 | 0 | 15.4 | 45.5 | 103 / 65 | 29 | +1.4% |
| 2024 | estimate | 44.8 | 0 | 15.3 | 46.5 | 103 / 52 | 25 | +1.4% |
| 2023 | estimate | 72.8 | 12.0 | 22.3 | 50.3 | 135 / 26 | 26 | +0.9% |
| 2025 | estimate | 51.2 | 0 | 23.3 | 44.6 | 141 / 37 | 26 | +1.5% |

![Robustness across weather years and neighbour slopes](../results/fig_capacity_robustness.png)

Source: [`results/capacity_scenarios.csv`](../results/capacity_scenarios.csv) (70 runs: seven settings × ten nuclear levels, including one with nuclear left free; one file per setting in [`results/capacity/`](../results/capacity/)). Battery value is the phase 1 battery (1 MW / 2 MWh, daily MILP, perfect foresight, no degradation cost) run as a price-taker on the model's prices.

What v3 says:
- **Keeping the existing nuclear fleet is the least-cost choice in every weather year and for every slope.** Nuclear left free always stops at 61.37 GW, and new EPR2 is never built. 60 GW costs 0.9–1.5% more (2.4% with 2024 demand); 70 GW costs 14–16% more, because the extra capacity is new build at about 141 USD/MWh. So the nuclear result does not depend on the weather year or on how neighbours react.
- **The trade assumption moves the rest of the mix.** When neighbours react, selling more than history pushes their price down and buying more pushes it up, so France stops using them as an unlimited battery: imports fall from 104 to 52 TWh, about 17 GW more onshore wind is built, and the system cost rises from 43.2 to 46.5 USD/MWh. Because the price curve is anchored at observed flows, this setting also keeps trade close to history, which is a limit of the method.
- **The weather year matters for wind and solar, not for nuclear.** 2023 had low nuclear availability (66% of installed capacity on average) and needs 73 GW of onshore wind, 12 GW of solar and 22 GW of gas. 2025 needs more gas than 2024 for its peaks. Solar PV is built only in those two years.
- **Battery value with trade is 24–41k USD/MW/yr in every setting**, mostly from ordinary price spreads (no hours at the price cap at 61.4 GW). Without trade it is 48–73k, with 21–22 scarcity hours supplying 73–84% of it. **No batteries are built in any of these runs** (none has a reserve requirement; see v4 below): a 2 h battery costs about 134k USD/MW/yr in these inputs, three to five times what it earns here from energy arbitrage.
- **Read with care.** The price response is linear and estimated, not modelled with the neighbours' own systems; 2023 offshore wind before mid-year is filled from national wind (ENTSO-E has no data); the 2035 demand keeps each weather year's shape; no unit commitment; no reserves or balancing markets, where most of a real battery's revenue comes from (see phase 1).

**Currency fix in v3.** v2 used neighbour prices and the 4,000 price cap in EUR as if they were USD, while all costs are in USD. v3 converts them at the ECB annual average (1.08 USD/EUR for 2023 and 2024, 1.13 for 2025). This and the price response change the v2 numbers: the v2 table had net imports of 8–26 TWh and battery values of 42–51k.

**Cross-check with NEA's Posy2.jl.** The same 2035 system (2024 weather, price-taker neighbours) was rebuilt with Posy2's component builders ([`julia/posy/cross_check.jl`](../julia/posy/cross_check.jl), Julia 1.12) and solved for four nuclear levels. With identical conventions, total costs agree to within 2 × 10⁻⁶ and capacities match ([`results/posy_cross_check.csv`](../results/posy_cross_check.csv)). Getting there exposed one real modelling difference: our default model is 0.2–0.4% cheaper because Nosy (the layer under Posy2) treats a flow as linear between hourly steps, so a cross-border flow is priced at the average of two neighbouring hourly prices, which removes part of the arbitrage value. In test runs without trade (80 GW of nuclear), the two tools agreed to within 3 × 10⁻⁶ from the start. Details in [`docs/model.md`](model.md).


## v4: does a reserve requirement get batteries built?

Every hour the system must now hold $R$ GW of upward and $R$ GW of downward reserve, which batteries, pumped storage, lakes and (in the first case) nuclear and gas plants running at the time can provide. Batteries must be able to sustain full activation for one hour ([`model.md`](model.md), v4). Main case: 2035 demand with trade, 2024 weather, estimated neighbour slope, 61.37 GW of nuclear. Today RTE buys 0.66–0.87 GW of aFRR in each direction.

| Requirement (GW each way) | Who can provide | Batteries built (GW / GWh) | System cost (USD/MWh) | Mean reserve price, up / down (USD/MW/h) | Hours with a reserve price, up / down |
|---|---|---|---|---|---|
| 0 | | 0 | 46.53 | | |
| 1 | storage, lakes, thermal | 0 | 46.59 | 4.7 / 0.0 | 1,348 / 0 |
| 3 | storage, lakes, thermal | 0.32 / 0.35 | 46.82 | 6.4 / 4.8 | 1,768 / 1,126 |
| 6 | storage, lakes, thermal | 3.30 / 3.57 | 47.34 | 6.5 / 4.9 | 1,802 / 1,259 |
| 1 | storage and lakes only | 0 | 46.68 | 4.4 / 6.5 | 1,296 / 1,931 |
| 3 | storage and lakes only | 1.55 / 1.68 | 47.02 | 4.7 / 6.6 | 1,373 / 2,213 |
| 6 | storage and lakes only | 4.66 / 5.05 | 47.54 | 4.8 / 6.8 | 1,458 / 2,538 |

Source: [`results/reserve_scenarios.csv`](../results/reserve_scenarios.csv) (one file per run in [`results/reserves/`](../results/reserves/)), which also lists who holds the reserve.

- **At today's requirement (1 GW), no batteries are built.** Lakes and pumped storage already have the headroom: lakes hold about 3 GW of upward reserve on average, because they rarely run at full power.
- **Batteries appear once the requirement exceeds what hydro can cover:** 0.3–1.6 GW at 3 GW, 3.3–4.7 GW at 6 GW. They are about one-hour batteries (1.08 GWh per GW, the minimum to sustain one hour of activation), built for reserve, not for arbitrage.
- **Nuclear and gas provide downward reserve but no upward reserve.** Holding upward room means running below available capacity, and that lost energy costs more than a battery.
- **Reserve is cheap in this model.** The mean reserve price is 4–7 USD/MW/h, and it is zero in most hours. That is far below the monthly averages of 9–54 EUR/MW/h paid in France's aFRR auction in 2025 (`results/afrr_inputs.csv`). The model has perfect foresight, no unit commitment, no ramping limits and treats all hydro headroom as available, so it understates what reserve costs. The real auction also prices risk and the small number of qualified providers.
- **Holding up to 6 GW each way raises system cost by at most 2.2%** (46.53 to 47.54 USD/MWh), and keeping the existing nuclear fleet is unchanged (nuclear was fixed at 61.37 GW in these runs).

[Back to the README](../README.md)
