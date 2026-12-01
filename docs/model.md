# Phase 1 — Battery arbitrage model

**Status: draft for discussion, not yet implemented.**

One optimisation problem per delivery day $d$, solved independently.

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
