# Phase 1 — Battery arbitrage model

**Status: implemented** (`src/bvf/battery.py`). Extensions (rolling horizon, greedy baseline, 15-min vs hourly) are at the end.

Base version: one optimisation problem per delivery day $d$, solved independently.

## Sets and time

- $T_d = \{1, \dots, N_d\}$: market time units (periods) of delivery day $d$, in Europe/Paris local time.
- $\Delta t$: period length in hours. $\Delta t = 1$ before 2025-10-01 and $\Delta t = 0.25$ from 2025-10-01 (see `assumptions.md`).
- $N_d$ is **not** fixed: with hourly periods it is 23, 24 or 25 (DST); with 15-min periods it is 92, 96 or 100. The code reads $N_d$ and $\Delta t$ from the data, never hard-codes 24.

## Parameters

| Symbol | Meaning | Default |
|---|---|---|
| $P$ | Power rating (charge and discharge) | 1 MW |
| $E$ | Energy capacity | 2 MWh |
| $\eta^{rt}$ | Round-trip efficiency | 0.90 |
| $\eta^{c} = \eta^{d} = \sqrt{\eta^{rt}}$ | Charge / discharge efficiency | ≈ 0.949 |
| $\underline{s}, \overline{s}$ | SOC bounds (fraction of $E$) | 0, 1 (to confirm) |
| $s_0$ | Initial and final SOC (fraction of $E$) | 0.5 |
| $c^{deg}$ | Degradation cost per MWh of throughput | TBD, to be sourced |
| $K$ | Max full cycles per day (optional) | none |
| $\lambda_t$ | Price used for scheduling in period $t$ (€/MWh) | forecast or actual, depending on strategy |

## Decision variables (per period $t \in T_d$)

- $c_t \ge 0$: charging power (MW, drawn from the grid)
- $p_t \ge 0$: discharging power (MW, delivered to the grid)
- $e_t$: energy stored at the **end** of period $t$ (MWh)
- MILP only: $u_t \in \{0, 1\}$, 1 if the battery is allowed to charge in period $t$

## Objective

$$
\max \; \sum_{t \in T_d} \lambda_t \,(p_t - c_t)\,\Delta t \;-\; c^{deg} \sum_{t \in T_d} (p_t + c_t)\,\Delta t
$$

Throughput is counted on grid-side energy, charge plus discharge. Whether $c^{deg}$ applies to charge + discharge or to discharge only changes its numerical meaning by roughly a factor of 2, so the chosen convention must match the source of the default value.

## Constraints

**Power limits**

$$0 \le c_t \le P, \qquad 0 \le p_t \le P \qquad \forall t$$

**SOC dynamics** (energy balance, the core constraint)

$$e_t = e_{t-1} + \eta^{c}\, c_t\, \Delta t - \frac{p_t}{\eta^{d}}\, \Delta t \qquad \forall t, \quad e_0 = s_0 E$$

Charging stores less than is drawn from the grid; discharging removes more from the battery than reaches the grid.

**SOC bounds**

$$\underline{s} E \le e_t \le \overline{s} E \qquad \forall t$$

**Terminal condition**

$$e_{N_d} = s_0 E$$

**Optional cycle limit** (one full cycle = $E$ MWh discharged)

$$\sum_t p_t\, \Delta t \le K E$$

**MILP only: no simultaneous charge and discharge**

$$c_t \le P\, u_t, \qquad p_t \le P\,(1 - u_t) \qquad \forall t$$

## Why the LP can charge and discharge at the same time

In the LP, nothing forbids $c_t > 0$ and $p_t > 0$ in the same period. Doing both at full power for one period changes the SOC by

$$\Delta e = \left(\eta^{c} - \tfrac{1}{\eta^{d}}\right) P\, \Delta t \approx -0.10\, P\, \Delta t < 0,$$

so it "burns" about 10% of the power as losses, while the net grid position $p_t - c_t$ is zero.

- When $\lambda_t \ge 0$ this is never profitable: it earns nothing and wastes stored energy. The LP optimum then does not use it (unless the solver returns one of several tied optima at $\lambda_t = 0$).
- When $\lambda_t < 0$, the battery is **paid to consume**. Once the SOC limit (or the 50% end-of-day target) stops it from simply charging more, it can still increase its paid grid consumption by burning energy. For example, $c_t = P$ and $p_t = \eta^{c}\eta^{d} P = 0.9P$ leave the SOC unchanged while drawing a net $0.1\,P$ from the grid every period. The LP therefore uses the battery as a free resistor (as long as $|\lambda_t|$ exceeds the degradation cost of the extra throughput). A real battery cannot do this: it is either charging or discharging.

What we will measure on real data:
1. Number of periods with $\min(c_t, p_t) > \varepsilon$ in the LP solution, and how many of them have $\lambda_t < 0$.
2. Revenue difference LP − MILP, per year and restricted to days with negative prices.

## Modelling assumptions to state in the README

1. Each day is optimised independently with SOC fixed at 50% at start and end, so no energy is carried between days. This understates value slightly; a rolling horizon with a terminal value of stored energy is a possible extension.
2. Price-taker: the battery's bids do not move the clearing price (reasonable for 1 MW).
3. Day-ahead only: no intraday, balancing or ancillary-service revenue.
4. No grid fees, taxes or auxiliary consumption.
5. Settlement: the schedule is chosen on the strategy's price $\lambda_t$ and paid at the actual day-ahead price $\pi_t$:
   $$\text{revenue}_d = \sum_t \pi_t\,(p_t - c_t)\,\Delta t - c^{deg}\sum_t (p_t + c_t)\,\Delta t$$

## Extension A — Rolling horizon with a terminal value of stored energy

**Why.** Fixing SOC at 50% at every midnight forbids carrying energy from a cheap evening into the next morning's peak, and the fixed end point is arbitrary. A rolling horizon lets SOC float across days.

**Decision timing.** At gate closure of day $D$ (D−1 12:00) the bids for $D$ must be final. Day $D-1$ was committed one day earlier, so its schedule, and therefore $e^{\text{start}}_D$ (SOC at 00:00 of $D$), is already known. Nothing about $D+1$ is committed yet.

**Problem solved at gate closure of $D$.** Window $W = T_D \cup T_{D+1}$ (all periods of $D$ and $D+1$, 47–50 hours; 48 h on a normal day). Same variables and constraints as the base model over $W$, with

$$e_0 = e^{\text{start}}_D \quad\text{(no terminal equality)},$$

and objective

$$\max \sum_{t \in W} \lambda_t (p_t - c_t)\Delta t_t \;-\; c^{deg}\sum_{t\in W}(p_t + c_t)\Delta t_t \;+\; v\, e_{|W|}.$$

Only the periods of $D$ are executed (bid); $e^{\text{start}}_{D+1}$ is the planned SOC at the end of $D$. Tomorrow the problem is solved again with new information.

**Price forecast over the window.** Perfect foresight uses actual prices of $D$ and $D+1$ (oracle). Persistence uses D−1 prices for both $D$ and $D+1$: they are the latest prices published before gate closure of $D$, so the information-set check still passes.

**Terminal value.** Energy left at the end of the window is worth what it could be sold for later, net of discharge losses and wear:

$$v = \eta^{d}\,\bar\lambda_{W} - c^{deg}, \qquad \bar\lambda_W = \text{mean forecast price over } W.$$

Without it ($v = 0$) the optimiser empties the battery at the end of every window; with too high a $v$ it never discharges. The terminal value matters less for $D$ the longer the window, which is why the window extends a full day beyond $D$. The first day starts at 50%.

## Extension B — Greedy pairing heuristic (stronger rule-based baseline)

The original rule moves only half the capacity once a day. The greedy baseline uses the full capacity and stays SOC-feasible by construction, without an optimiser:

1. Start from an empty schedule and the SOC path $e_t = s_0 E$ for all $t$.
2. List all period pairs $(i, j)$, $i \ne j$, and sort by forecast spread $\eta^{c}\eta^{d}\lambda_j - \lambda_i$, largest first.
3. For each pair, charge $x$ MW in $i$ and discharge $\eta^{c}\eta^{d}x$ MW in $j$. This stores $\eta^c x\Delta t$ and removes exactly that amount, so the end-of-day SOC is unchanged. $x$ is the largest value that keeps power within $[0, P]$ in both periods, leaves no period both charging and discharging, and keeps $\underline{s}E \le e_t \le \overline{s}E$ between $i$ and $j$ (SOC rises between $i$ and $j$ if $i < j$, falls if $j < i$).
4. Accept the pair only if its forecast profit per MW charged is positive:
   $\eta^{c}\eta^{d}\lambda_j - \lambda_i - c^{deg}(1 + \eta^c\eta^d) > 0$; stop at the first pair that fails (later pairs have smaller spreads).

It schedules on the same persistence forecast and returns to 50% SOC, so it is directly comparable to the persistence MILP: the gap between them is the value of optimisation itself.

## Extension C — 15-minute vs. hourly scheduling

Since 2025-10-01 the day-ahead market clears in 15-minute periods. Question: how much of the battery's value comes from the finer resolution?

For each day $D$ from 2025-10-01 on, with actual 15-min prices $\pi_q$:

- **15-min schedule**: base MILP on $\pi_q$ with $\Delta t = 0.25$.
- **Hourly schedule**: average prices per clock hour (grouped by UTC hour, so DST days work), $\bar\pi_h = \frac14\sum_{q\in h}\pi_q$; solve the base MILP with $\Delta t = 1$; hold the same power over the four quarters of each hour.

Both schedules are settled on the actual 15-min prices $\pi_q$. Because a constant-in-the-hour schedule is also feasible in the 15-min model, the 15-min schedule always earns at least as much under perfect foresight; the difference is the value of 15-min resolution. The same comparison is run with persistence forecasts.

## Extension D — Relaxing the price-taker assumption

**Question.** All results above assume one 1 MW battery that does not move prices. France had about 1.6 GW of batteries in service at the end of 2025 (RTE). If a fleet of that size, or larger, did day-ahead arbitrage, how much would it compress the spreads it lives on?

**Price response.** Within a day, model the day-ahead price as locally linear in residual load $R_t$ (load − wind − solar):

$$\lambda_t = a_d + \beta R_t + \varepsilon_t ,$$

with a day fixed effect $a_d$ (fuel and CO₂ prices, season, nuclear availability) and slope $\beta$ (€/MWh per MW), estimated by OLS on within-day deviations, hourly, using RTE eCO2mix data.

**Fleet.** $N$ MW of identical batteries, each with per-MW schedule $(c_t, p_t)$, change residual load by $N(c_t - p_t)$, so prices become

$$\lambda'_t = \lambda_t + \beta N (c_t - p_t).$$

**Competitive equilibrium.** If every battery is small and takes $\lambda'$ as given, the equilibrium schedule maximises

$$\sum_t \Big[\lambda_t (p_t - c_t) - \tfrac{\beta N}{2}(p_t - c_t)^2\Big]\Delta t - c^{deg}\sum_t (p_t + c_t)\Delta t$$

subject to the base-model constraints (LP relaxation; with $c^{deg} = 4$ the LP and MILP coincide on almost all days). Its first-order conditions are exactly "each battery optimises against $\lambda'$". The quadratic term is convex, and is linearised with tangent cuts so that HiGHS can solve it as an LP. Revenue per MW is then evaluated at the equilibrium prices $\lambda'$.

**Limits.** Perfect foresight; one linear slope for all hours and years; prices observed in 2023–2026 already include the existing batteries' effect; neighbouring countries, hydro and demand response are only in $\beta$ to the extent they show up in the historical relation; the slope is a reduced-form correlation, not a causal supply curve.

---

## Extension E — Day-ahead arbitrage plus aFRR capacity

**Question.** How much does the battery earn if, each day, it can also sell aFRR (secondary reserve) capacity to RTE, and how does that change its day-ahead schedule?

**Market.** RTE buys aFRR capacity in a daily auction for the next day, upward and downward separately; a seller is paid a price per MW and hour for the capacity it holds available. The auction closes before day-ahead gate closure, so both decisions are taken on D-1 with the same information. Prices are ENTSO-E's "price of reserved balancing reserves" for France (aFRR, daily contracts), converted from EUR per MW and market time unit to EUR/MW/h (see `docs/assumptions.md`), averaged by hour and mapped to every market time unit of that hour.

**Additional variables** for each period $t$: $r^+_t, r^-_t \ge 0$, upward and downward aFRR capacity held (MW).

**Objective.** The day-ahead objective plus capacity revenue:
$$\max \sum_t \Big[ \lambda_t (p_t - c_t) + \pi^+_t r^+_t + \pi^-_t r^-_t - k^{deg}(p_t + c_t) \Big] \Delta t$$
with $\pi^\pm_t$ the aFRR capacity prices (€/MW/h).

**Additional constraints.**

- Power headroom around the day-ahead position: $p_t - c_t + r^+_t \le \bar P$ and $c_t - p_t + r^-_t \le \bar P$.
- Energy headroom: the battery must be able to deliver its reserve at full activation for $H$ hours, from the state of charge at the start and at the end of each period:
$$e - r^+_t H / \eta_d \ge \underline E, \qquad e + r^-_t H \eta_c \le \bar E, \qquad e \in \{e_{t-1}, e_t\}.$$

All other constraints are those of the base model (SOC balance, 50% at midnight, binary that forbids charging and discharging at once).

**Simplifications.**

- Activation energy is neither paid nor modelled: the reserve is assumed to be activated upwards and downwards equally over the day, so its net effect on the state of charge is zero. This understates revenue (activated aFRR energy is paid) and ignores the state-of-charge drift that a real operator has to manage.
- $H$ is the time the battery must sustain full activation before a new set point can take effect. RTE's certification template for aFRR from storage requires the service to be provided continuously over the whole programming period, and lets the battery correct its state of charge only by changing its set point through the programming process, respecting the programming step and the neutralisation delay. In the worst case, the battery must therefore hold out for the neutralisation delay (60 minutes) plus one programming step (1 hour until 26 January 2026, 15 minutes from 27 January 2026): $H = 2$ h until 26 January 2026 and $H = 1.25$ h after. This is the base case ("RTE rules"); it is this project's reading of the rules, not a figure stated in them. Results are also shown for 0.5, 1 and 2 h throughout. Sources in `docs/assumptions.md`.
- The battery is a price-taker in the aFRR auction. RTE needs well under 1 GW of aFRR in each direction, so a fleet of batteries saturates this market quickly; the results are the value for the first MW, not for the fleet.

**Strategies.** *Perfect foresight* optimises on the actual day-ahead and aFRR prices of day D. *Persistence* optimises on the prices of D-1 for both and is settled at the actual prices of D, keeping the reserve it committed. Both are compared with the same strategy without aFRR, over the days with aFRR prices.

# Phase 2 — Price forecasting and the value of accuracy

**Status: in progress (first results in README; extensions below).**

## Question

How much revenue does a better price forecast buy? Every forecast is used the same way as in phase 1: schedule day $D$ with the base MILP on the forecast $\hat\lambda_t$, settle at actual prices $\pi_t$.

## Information set

A forecast for day $D$ may only use data published before gate closure, D-1 12:00. Checked sources:

| Candidate feature | Published | Usable? |
|---|---|---|
| Day-ahead prices of D-1 and earlier | D-2 ~13:00 for D-1 | Yes |
| Calendar (hour, quarter-hour, weekday, month, French public holidays) | Known in advance | Yes |
| Day-ahead total load forecast (ENTSO-E) | By law no later than 2 h before day-ahead gate closure (Reg. 543/2013, Art. 6.1(b)) **but "updated when significant changes occur"**; the platform keeps the latest version | Only with care: the stored value may be a post-gate-closure update |
| RTE eCO2mix "prévision J-1" | RTE: available from midnight before the day and "updated several times a day"; no single publication time; ODRÉ stores one value | Not in the main model (look-ahead risk); used only in a labelled sensitivity |
| Wind / solar day-ahead forecasts | Not yet verified | Not used |

The main model therefore uses **only past prices and calendar features**. A test perturbs all prices from day $D$ onward and checks that the features for $D$ do not change.

## Models

1. **Persistence** (phase 1): $\hat\lambda_{D,t} = \pi_{D-1,t}$ at the same clock time.
2. **Seasonal naive**: $\hat\lambda_{D,t} = \pi_{D-7,t}$ (same weekday last week).
3. **LightGBM** gradient-boosted trees, one model for all periods. Features for period $t$ of day $D$:
   - lags at the same clock time: $\pi_{D-1,t}, \pi_{D-2,t}, \pi_{D-7,t}$;
   - daily statistics of D-1: mean, min, max, standard deviation; mean of D-7;
   - calendar: hour, minute, weekday, month, holiday flag for $D$, 15-min-market flag.

   Objective: L1 (MAE), since arbitrage value depends on the price shape and L1 is robust to price spikes.

## Training without look-ahead

Expanding window, retrained monthly: forecasts for every day of month $M$ come from a model trained on all days up to the end of month $M-1$. This is legal: the last training day is at most D-1, whose prices are public at D-2 13:00. The first forecast month is 2024-01 (one year of training data); evaluation runs 2024-01 to 2026-11.

## Metrics

- **Accuracy**: MAE and RMSE (€/MWh), overall, by year, and in negative-price periods.
- **Value**: settled revenue (€/MW/yr) and share of perfect foresight, as in phase 1; revenue earned in negative-price periods.

## How much is 1 €/MWh of MAE worth?

MAE alone does not determine revenue: adding the same constant to every price of a day changes MAE but not the optimal schedule, because arbitrage only depends on price differences. Two synthetic experiments make this explicit, using $\hat\lambda_t = \pi_t + \varepsilon_t$:

- **Independent noise**: $\varepsilon_t \sim \mathcal N(0, \sigma^2)$ i.i.d. across periods ($\text{MAE} \approx 0.8\sigma$). This scrambles the daily shape.
- **Daily level error**: $\varepsilon_t = \varepsilon_D \sim \mathcal N(0,\sigma^2)$, the same for all periods of a day. This has the same MAE but leaves the shape intact, so revenue should not change.

Plotting share of perfect foresight against MAE for a grid of $\sigma$ gives a curve; its slope near the MAE of the real forecasts is the value of 1 €/MWh of MAE (€/MW/yr). The real forecasts are placed on the same chart.

## Shape-aware accuracy metrics

The noise experiment shows that the level of a day's forecast does not matter for arbitrage; only its shape does. For a day with actual prices $\pi_t$ and forecast $\hat\lambda_t$, $t = 1..n$, three metrics ignore the level:

- **Shape MAE** (demeaned MAE): $\frac1n\sum_t \big|(\hat\lambda_t - \bar{\hat\lambda}) - (\pi_t - \bar\pi)\big|$, where bars are daily means. A pure level error gives 0.
- **Rank correlation**: Spearman correlation between $\hat\lambda$ and $\pi$ within the day.
- **Extreme-period hit rate**: let $k = \lceil (E/P)/\Delta t\rceil$ be the number of periods needed to fully charge (2 h → 2 hourly or 8 quarter-hour periods). With $L_k(x)$ the $k$ cheapest and $H_k(x)$ the $k$ most expensive periods of $x$,
  $$\text{hit} = \frac{|L_k(\hat\lambda)\cap L_k(\pi)| + |H_k(\hat\lambda)\cap H_k(\pi)|}{2k}.$$
  Ties are broken by period order.

**Which metric explains value?** Daily regret is $R_D = \text{revenue}^{PF}_D - \text{revenue}^{m}_D$ (€). Volatile days have both larger forecast errors and larger regrets in euros, so regret is also measured as a share of what was available, $R_D / \text{revenue}^{PF}_D$ (days with $\text{revenue}^{PF}_D > 0$). For each metric, the Spearman correlation with both forms of regret across all (day, model) pairs of the real forecasts is reported, and the same metrics are added to the noise experiment.

## Forecasts in the rolling horizon

Extension A (48 h window, terminal value, SOC carried over) is rerun with each forecast. At gate closure of D only a forecast of D exists; the D+1 half of the window is filled with the same forecast of D, matched by clock time (`map_by_clock`). This uses no extra information: the persistence version is then identical to phase 1's rolling persistence, which is used as a check. Perfect foresight uses actual prices of D and D+1, as before.

## Look-ahead sensitivity: RTE J-1 load forecast

To bound what a load forecast could add, a second LightGBM model also gets RTE's J-1 national load forecast for day D (eCO2mix `prevision_j1`): the value at period $t$, and the day's mean, minimum and maximum. RTE updates this forecast several times a day and ODRÉ keeps one value, so it may include information from after gate closure. Results are labelled **look-ahead sensitivity**, not a tradable strategy. The ENTSO-E day-ahead load forecast (due 2 h before gate closure) replaces it once the API key is set up.

# Phase 3 — French capacity expansion and hourly dispatch (Julia/JuMP)

**Status: in progress.**

## Question

For a France-like single-zone system, what is the least-cost mix of capacity for a given nuclear fleet size (or carbon cap), what do hourly prices look like, and what is a battery worth in each case?

## Scope and simplifications (v1)

- One zone (France), one weather year of hourly data (2024 by default, sensitivity on 2023). **No interconnections**: France is a large net exporter, so this changes prices; stated as a limitation.
- Greenfield for new technologies, **existing hydro kept as it is** (run-of-river as a fixed profile, lakes dispatchable within monthly energy budgets). Pumped storage is left out of v1 (no sourced energy capacity yet); this overstates the value of batteries.
- Linear programme (no unit commitment, no ramping, no minimum load). Nuclear output is limited by a monthly availability profile derived from observed output.
- Costs: OECD NEA / EPRI, *The Costs of Generating Electricity 2025*, France rows, 5% real discount rate, as in the report. Values in USD as published; the model's prices are therefore in USD/MWh.

## Sets

- $h \in H$: hours of the weather year ($|H| = 8760$ or $8784$).
- $g \in G$: dispatchable and variable generators: nuclear (new or LTO), onshore wind, offshore wind, solar PV, CCGT, OCGT, hydro (lakes).
  Nuclear has two tiers: **LTO** of the existing fleet (at most the installed 61.37 GW, at the report's LTO cost, 20 extra years) and **new build** (EPR2, near-term cost). A scenario fixes total nuclear capacity $\bar K$; LTO is used first since it is cheaper.
- $s \in S$: storage (lithium-ion battery).

## Parameters

- $D_h$: demand (MW), from eCO2mix `consommation`, optionally scaled to a target annual energy.
- $A_{g,h} \in [0,1]$: availability. Wind and solar: hourly capacity factor $= \text{output}_h / \text{capacity}_h$, with installed capacity interpolated linearly between end-of-year values (ODRÉ `parc-prod-par-filiere`). Nuclear: monthly maximum of observed output divided by installed capacity. CCGT, OCGT: 1.
- $R_h$: run-of-river output (MW), observed `hydraulique_fil_eau_eclusee`; $\bar K^{lake}$ and $E^{lake}_m$: lake capacity (maximum observed output) and monthly energy (observed).
- $c^{fix}_g$ (USD/MW/yr): annualised fixed cost (investment incl. interest during construction, decommissioning, fixed O&M). The report gives each component per MWh at its own reference capacity factor $CF^{rep}_g$, computed with its 5% discount rate, lifetimes and construction profiles. Multiplying back gives the levelised fixed cost per MW-year:
  $$c^{fix}_g = (\text{Inv}_g + \text{Decom}_g + \text{FOM}_g)\cdot CF^{rep}_g \cdot 8760.$$
  This reproduces the report's own annualisation exactly instead of re-deriving interest during construction. Check: the report's cost components add up to its LCOE for every technology used (`config/costs_nea_cge2025.csv`).
- $c^{var}_g$ (USD/MWh): fuel + variable O&M; plus $p^{CO_2} \cdot e_g$ where $e_g$ (t/MWh) is the report's carbon cost divided by its carbon price (USD 50/t).
- Battery: power cost $c^{P}$ (USD/MW/yr) and energy cost $c^{E}$ (USD/MWh/yr); efficiencies $\eta^c = \eta^d = \sqrt{0.85}$ (the report's 85% round trip). Until a sourced split between power and energy costs is found, v1 fixes the duration at 4 h ($K^E = 4K^P$) and uses the report's 4 h cost per kW.
- $c^{VoLL}$ = 4,000 per MWh of unserved energy (the SDAC reference maximum clearing price, ACER).

## Decision variables

- $K_g \ge 0$: capacity (MW); for nuclear either free or fixed by the scenario.
- $x_{g,h} \ge 0$: generation (MWh in hour $h$).
- $K^P, K^E \ge 0$: battery power (MW) and energy (MWh); $q^c_h, q^d_h \ge 0$ charge and discharge; $\ell_h$ state of charge.
- $u_h \ge 0$: unserved energy; $z_h \ge 0$: curtailment.

## Objective

$$\min \sum_g c^{fix}_g K_g + c^P K^P + c^E K^E + \sum_h \Big( \sum_g c^{var}_g x_{g,h} + c^{VoLL} u_h \Big)$$

## Constraints

Energy balance (its dual $\lambda_h$ is the hourly price):

$$\sum_g x_{g,h} + R_h + q^d_h - q^c_h + u_h - z_h = D_h \qquad \forall h \quad [\lambda_h]$$

Availability: $x_{g,h} \le A_{g,h} K_g$. Variable renewables are not forced to produce (curtailment is implicit), so $z_h$ only absorbs run-of-river surplus.

Lakes: $x_{lake,h} \le \bar K^{lake}$, $\sum_{h \in m} x_{lake,h} = E^{lake}_m$ for each month $m$.

Battery: $\ell_h = \ell_{h-1} + \eta^c q^c_h - q^d_h/\eta^d$, cyclic ($\ell_0 = \ell_{|H|}$), $0 \le \ell_h \le K^E$, $q^c_h, q^d_h \le K^P$. No binary: with positive prices in the dual and losses, simultaneous charge and discharge only happens when the balance has surplus energy to burn, which curtailment already covers.

Scenarios: nuclear capacity fixed at several levels ($K_{nuc} = \bar K$); optional carbon cap $\sum_{g,h} e_g x_{g,h} \le \text{CO}_2^{max}$ (its dual is the implied carbon price).

## Outputs

- Least-cost capacities, annual system cost, average cost per MWh of demand.
- Price duration curve from $\lambda_h$ and its daily spreads.
- **Battery value**: the phase 1 battery (1 MW / 2 MWh, daily MILP, perfect foresight) run as a price-taker on $\lambda_h$; in a long-run equilibrium the marginal battery earns exactly its annualised cost, so this is compared with $c^P + 2 c^E$ per MW.
- System cost against nuclear capacity, and the range of nuclear capacity whose cost is within 1% of the minimum (following the near-optimal analysis in NEA's Swedish system-cost study).

## Cross-check with Posy2.jl

The same system (demand, profiles, costs) is rebuilt in NEA's open-source Posy2.jl (v0.2.0, `julia/posy/cross_check.jl`) and compared on system cost, capacities and hourly prices. Posy2 builds its own JuMP model from component "builders", so agreement tests our formulation, not just the solver.

Where the two tools differ by construction, our model gets a switch so that both solve the same problem:

| Item | Our default | Posy2 | Cross-check setting |
|---|---|---|---|
| Year length | 8,784 h (2024 is a leap year) | 8,760 h required | 29 February dropped in both; demand scaled so the hourly level is unchanged |
| Battery | $K^P$, $K^E$ free, split costs | one power capacity, fixed duration | $K^E = 4K^P$ in both, whole 4 h cost on power |
| Storage losses | $\sqrt\eta$ on charge and on discharge | all on charge | all on charge in both (`charge_side_losses`) |
| Lakes | monthly energy budgets | reservoir with a yearly intake | observed hourly output in both (`lake_fixed`) |
| Fixed costs | annualised from the NEA/EPRI USD/MWh rows | annualised from overnight cost | our annual cost passed to Posy2 as fixed O&M, so no annualisation difference |

Nuclear availability is a Posy2 `capacity_multiplier`, wind and solar profiles are `makeintermittentsource` profiles, unserved energy is a dispatchable at VoLL, neighbours are `makepricelink` with the same spot prices and caps, and pumped storage is `makehydroreservoir` with no natural intake. The fixed GB exchange is added to the demand profile. If both models are right, total costs agree to solver tolerance and hourly prices agree wherever the dual is unique.

**One more convention difference, found by the cross-check.** With the switches above, the first comparison still showed Posy2 0.2–0.3% more expensive, and only when trade was on (in test runs without trade at 80 GW of nuclear, the two costs agreed to within $3\times10^{-6}$). The cause is how Nosy, the modelling layer under Posy2, integrates a flow against a time-varying price. Nosy treats a flow as a value at each time step, linear in between (`VariableCost` with `style=:step` in Nosy v0.3.0), so the cost of the flow $f_h$ is
$$\sum_h p_h \,\frac{f_h + f_{h+1}}{2} \;=\; \sum_h f_h \,\frac{p_{h-1} + p_h}{2}\quad\text{(circular year)},$$
while our model treats $f_h$ as constant over hour $h$ and charges $\sum_h p_h f_h$. With constant costs (fuel, O&M) the two sums are equal, which is why only the trade term differs. Averaging two neighbouring hourly prices removes part of the hour-to-hour price spread, so trade is worth less in Posy2. Posy2 also rounds spot prices to cents. Running our model with the prices $(p_{h-1}+p_h)/2$, rounded as in Posy2, reproduces Posy2's cost to within $2	imes10^{-6}$ in every case.

Neither convention is wrong; they model different things. Day-ahead products are hourly (now 15-minute) blocks, so the block convention is the one that matches how French cross-border trade is settled, and it stays the default here.

## Phase 3 v2 additions

**Demand 2035.** $D^{2035}_h = D^{2024}_h \cdot 580 / \sum_h D^{2024}_h$ (RTE Bilan prévisionnel 2025, "décarbonation rapide": 580 TWh of domestic consumption in 2035). The hourly shape of 2024 is kept; new uses (electric vehicles, heat pumps, electrolysers) would change it, which is a stated limitation.

**Offshore wind** is offered as a candidate with an hourly capacity factor from ENTSO-E actual generation (production type B18) divided by installed capacity, interpolated between 1 January of the year and 1 January of the next.

**Interconnections.** For each neighbour $b$ with a day-ahead price on ENTSO-E (BE, DE-LU, CH, IT-North, ES), France can export $e_{b,h} \in [0, \bar E_b]$ and import $m_{b,h} \in [0, \bar M_b]$ at the observed 2024 neighbour price $p_{b,h}$:
$$\text{objective} \mathrel{+}= \sum_{b,h} p_{b,h}\,(m_{b,h} - e_{b,h}), \qquad \text{balance: } \dots + \sum_b (m_{b,h} - e_{b,h}) \dots$$
$\bar E_b$ and $\bar M_b$ are the largest hourly scheduled exchanges observed on each border in 2024 (ENTSO-E, total commercial schedules), a proxy for the capacity made available to the market. Flows with Great Britain (no price on ENTSO-E since 2021) are fixed at their observed 2024 values. Neighbour prices are exogenous: France is a price-taker towards Europe. This is a strong assumption, especially with 2035 demand, and results are shown with and without trade.

Curtailment is limited to run-of-river output ($z_h \le R_h$), so the model cannot import at negative prices and throw the energy away; wind and solar are curtailed through $x_{g,h} \le A_{g,h}K_g$.

**Pumped storage (existing).** Turbine and pump power $P^{ps}$ = installed capacity reported to ENTSO-E (5.06 GW). Round-trip efficiency $\eta^{ps}$ = 2024 turbined energy / pumped energy (eCO2mix), split equally between pumping and turbining. Energy capacity $E^{ps}$ = the range (max − min) of the reservoir level implied by the observed 2024 schedule, $L_t = \sum_{\tau \le t} (\sqrt{\eta^{ps}}\,\text{pump}_\tau - \text{turbine}_\tau/\sqrt{\eta^{ps}})$: the smallest reservoir that could have run the 2024 schedule. Natural inflows into mixed plants are ignored.

**Battery power and energy costs.** NREL's bottom-up model for a 4 h system gives an energy component of 241 $/kWh and a power component of 372 $/kW (2024$), so the power share of a 4 h system's cost is $s_P = 372/(4\cdot 241 + 372) = 0.278$. This share is applied to the NEA/EPRI France 4 h cost: $c^P = s_P\,c^{fix}_{4h}$ per MW and $c^E = (1-s_P)\,c^{fix}_{4h}/4$ per MWh. $K^P$ and $K^E$ are then free; the only link is $q^c_h, q^d_h \le K^P$ and $\ell_h \le K^E$.

## Phase 3 v3: neighbours that react, and several weather years

**Currency.** Neighbour prices are published in EUR/MWh and the NEA/EPRI costs are in USD. From v3 the neighbour prices are converted with the ECB annual average reference rate of their year (USD per EUR), and the cost of unserved energy is the SDAC cap of 4,000 EUR/MWh converted at the same rate. Up to v2 the EUR prices were used as if they were USD.

**Price-responsive neighbours.** In v2 France could sell or buy up to the border limit at the observed price in every hour. That overstates trade: a French export lowers the neighbour's price. In v3 the price of neighbour $b$ in hour $h$ depends on France's net export $n_{b,h}$ to it:
$$p_{b,h}(n) = p^{obs}_{b,h} - s_b\,(n - n^{obs}_{b,h}),$$
where $p^{obs}$ and $n^{obs}$ are the observed price and net scheduled export of the weather year, so that the observed point lies on the curve, and $s_b \ge 0$ is the slope (USD/MWh per MW). The trade term in the objective is minus the area under this curve, measured from the observed point, which gives the competitive outcome (France's marginal cost equals the neighbour's price at the border, unless the border is full):
$$\text{trade cost}_{b,h} = -p^{obs}_{b,h}\,n^{obs}_{b,h} - \int_{n^{obs}_{b,h}}^{n_{b,h}} p_{b,h}(x)\,dx .$$
The first term is a constant; with $s_b = 0$ the whole expression is $-p^{obs}_{b,h} n_{b,h}$, the v2 price-taker term.
It is linearised with $K$ tranches on each side of $n^{obs}$. With room $U = \bar E_b - n^{obs}$ above and $D = n^{obs} + \bar M_b$ below, tranche $k$ has width $U/K$ (resp. $D/K$) and the price at its midpoint:
$$n_{b,h} = n^{obs}_{b,h} + \sum_k u_{b,h,k} - \sum_k d_{b,h,k},\qquad 0 \le u_k \le U/K,\quad 0 \le d_k \le D/K,$$
$$\text{trade cost}_{b,h} = -p^{obs} n^{obs} - \sum_k \Big(p^{obs} - s_b\,\tfrac{(k-\frac12)U}{K}\Big) u_k + \sum_k \Big(p^{obs} + s_b\,\tfrac{(k-\frac12)D}{K}\Big) d_k .$$
The marginal revenue of exporting falls and the marginal cost of importing rises with $k$, so the tranches fill in order without integer variables. The midpoint prices make the area exact for full tranches. $K = 4$. Flows with GB stay fixed.

The slope $s_b$ is estimated as in phase 1 for France: the within-day OLS slope of the neighbour's day-ahead price on its residual load (ENTSO-E day-ahead load forecast minus day-ahead wind and solar forecasts), with day fixed effects, 2024 (`scripts/estimate_neighbour_slopes.py`). A French export of 1 MW is treated like 1 MW less residual load in the neighbour. This ignores that neighbours are coupled with other countries, which spreads a French export over a larger market and makes the true slope smaller. The estimates are an upper bound, especially for small, well-connected zones (Belgium 18 and Switzerland 15 EUR/MWh per GW, against 3.4 for Germany-Luxembourg; `results/neighbour_price_slopes.csv`). The results are therefore shown for $s = 0$ (price-taker), half the estimate and the estimate.

**Weather years.** The model is run with the hourly inputs of 2023, 2024 and 2025 (demand shape, wind, solar and offshore capacity factors, nuclear availability, run-of-river and lake output, pumped-storage schedule, neighbour prices and observed flows), each scaled to the same 2035 demand of 580 TWh. Earlier years are left out: ENTSO-E has no French offshore wind before 2023, and 2022 combines the nuclear corrosion outages with the gas price crisis. Nuclear availability is taken from the same year, so 2023 (mean availability 0.66, still recovering from the corrosion outages) is a low-availability stress case rather than a pure weather effect.

## Phase 3 v4: a reserve requirement

**Question.** Phase 1 found that aFRR capacity pays a battery far more than arbitrage, and the capacity model so far builds no battery because it only values energy. Does a requirement to hold balancing reserve change that?

**Requirement.** In every hour the system holds at least $R$ MW of upward and $R$ MW of downward reserve. RTE buys 660–870 MW of aFRR in each direction today (monthly means, ENTSO-E); a 2035 system with far more wind and solar will need more. $R$ is a scenario input: 1, 3 and 6 GW.

**Who can provide it.** New variables $r^\pm_{i,h} \ge 0$ for each provider $i$, with $\sum_i r^+_{i,h} \ge R$ and $\sum_i r^-_{i,h} \ge R$.

- *Batteries and pumped storage* (power $P$, energy $E$, net output $q^d_h - q^c_h$, level $e_h$): power headroom $q^d_h - q^c_h + r^+_h \le P$ and $q^c_h - q^d_h + r^-_h \le P$, and enough energy to sustain full activation for $H_{res}$ hours from the level at the start and end of the hour: $e - r^+_h H_{res}/\eta_d \ge 0$ and $e + r^-_h H_{res}\,\eta_c \le E$ for $e \in \{e_{h-1}, e_h\}$. Same as phase 1, extension E. $H_{res} = 1$ h.
- *Lakes*: $\ell_h + r^+_h \le \bar\ell$ and $r^-_h \le \ell_h$.
- *Thermal plants* (nuclear, CCGT, OCGT): without unit commitment, a plant at zero output could otherwise offer its whole capacity as reserve. Reserve is therefore limited to a share $\rho_g$ of current output, as spinning reserve: $r^\pm_{g,h} \le \rho_g x_{g,h}$, with $x_{g,h} + r^+_{g,h} \le a_{g,h} K_g$. Base case $\rho = 0.05$ for nuclear and 0.10 for gas, a rough stand-in for how fast these plants can move within the five minutes of an aFRR activation. A second case sets $\rho = 0$: only storage and lakes can provide reserve.
- Wind, solar, run-of-river and neighbours provide none.

Activation energy is assumed to net to zero over time and is not modelled. Holding reserve has no cost of its own: its cost is the output or storage room it takes away from energy. The dual of each requirement is the hourly reserve price.

**What to look for.** Whether batteries are built, how large they are, and the reserve prices. Runs use 2035 demand with trade, 2024 weather and the estimated neighbour slope, at 61.37 GW of nuclear (the least-cost level so far).

