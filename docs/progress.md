# Progress log

## 2026-12-01 — Session 1: environment (step 0)

**Done**
- Installed Git 2.56.1, GitHub CLI 2.106.0, VS Code 1.148.0 (winget, user scope).
- Reused the existing Anaconda install (conda 25.11.1) instead of Miniconda; ran `conda init powershell`.
- Created conda env `bvf` (Python 3.12.16, conda-forge). Notable versions: pandas 3.1.2, lightgbm 4.7.0, scikit-learn 1.9.1.
- Verified Pyomo + HiGHS (`appsi_highs`) on a 2-variable LP (obj 12) and a small MILP (obj 20 vs. LP relaxation 21). Kept as `tests/test_solver.py`.
- Created the repository skeleton locally.

**Issues / notes**
- pandas 3.x is installed (copy-on-write and string dtype are defaults); keep this in mind when following older tutorials.

- Initial commit pushed to the public repo `tianzhaowuu/battery-value-france` (author: Tianzhao Wu, GitHub noreply email).

- Verified and documented in `docs/assumptions.md`: 15-min day-ahead MTU from delivery day 2025-10-01; ENTSO-E API access procedure; Energy-Charts FR prices work without a key (DST days 23/25 periods confirmed) but can be slow.

- `docs/model.md` agreed with defaults (SOC 0–100%, degradation cost on charge + discharge throughput, no cycle cap). Degradation cost temporarily 0 until a sourced value is found.
- Implemented `timeutils.py`, `battery.py` (LP/MILP), `data.py` (Energy-Charts, monthly cache); 23 tests pass.
- Downloaded FR prices 2023-01-01 to 2025-11-30 (29,955 values, no NaN or duplicates; all 1,065 days complete).
- `scripts/compare_lp_milp.py` → `results/lp_vs_milp_by_year.csv`. Every simultaneous charge/discharge period in the LP is at a negative price or exactly 0 €/MWh; the 17 at 0 €/MWh are ties (no gain), not real burning.

- Gate closure and publication times verified and documented.
- `strategies.py` (perfect foresight, D-1 persistence, rule-based), `backtest.py`, `scripts/run_backtest.py` → `results/backtest_*.csv`; 33 tests pass. Information-set check raises if a non-exempt strategy uses data published after gate closure.
- First backtest (degradation cost 0): persistence captures 71–77% of perfect foresight per year, rule-based 32–34%. Perfect foresight cycles 2.1–2.6 times/day, which is unrealistic without a degradation cost.

**Issues / notes**
- Rule-based baseline moves only half the capacity (one half-cycle/day) so it is always SOC-feasible; this makes it a weak baseline.
- 2025 covers Jan–Nov only; yearly €/MW figures are annualised by days covered.

- Degradation cost default set to 4 €/MWh of charge + discharge throughput (Schaurecker et al., Applied Energy 2026; derivation in `assumptions.md`). Rule-based strategy now also skips days whose forecast spread does not cover wear.
- Rerun with 4 €/MWh: persistence 65–71% of perfect foresight, rule-based 33–37%; perfect foresight 1.7–1.9 cycles/day.
- With 4 €/MWh, the LP never charges and discharges simultaneously on 2023–2025 data (LP = MILP to the cent): burning needs prices below roughly −76 €/MWh. At 0 €/MWh the LP overstates revenue by 0.05–0.24%.
- `scripts/run_sensitivity.py` → `results/sensitivity.csv` (one-at-a-time: duration, efficiency, degradation cost).

- Figures (`scripts/make_figures.py` → `results/fig_*.png`) and README with key numbers, method, assumptions, limitations and reproduce commands. Phase 1 pushed to GitHub.
- Fixed a crash: numpy matrix products crashed with MKL 2026 on this machine (Windows fatal exception 0xc06d007f); switched the env to OpenBLAS and pinned it in `environment.yml`. Solver results are unaffected (HiGHS does not use numpy BLAS).


## 2026-12-01 — Session 1 (cont.): phase 1 extensions

**Done**
- Extended data to 2026-11-30 (Energy-Charts has no prices for 2026-11-21; that day and the next are skipped).
- Math for three extensions in `docs/model.md`: rolling 48 h horizon with terminal value, greedy pairing heuristic, 15-min vs hourly scheduling.
- Code + tests (38 pass): `optimise_window`, `run_rolling`, `greedy_schedule`, `scripts/compare_resolution.py`. Tightened HiGHS MIP gap to 1e-7 (default 1e-4 let a test find the greedy beating the "optimal" MILP).
- Reran everything; README updated with the new results; pushed.

**Findings**
- Greedy heuristic ≈ persistence MILP (within 1%): with a naive forecast the forecast is the bottleneck.
- Rolling horizon: +7–15% (perfect foresight) and +9–21% (persistence) vs. fixed 50% at midnight.
- 15-min vs hourly scheduling (2025-10 to 2026-11): +18% under perfect foresight, only +5.6% with persistence.
- With 4 €/MWh degradation, LP burning shows up on 4 days in 2026 (deeply negative prices).

**Next**
- ENTSO-E API access (requested via project chat); switch the primary source when the key arrives and check prices match Energy-Charts.
- `docs/cv_lines.md` and `docs/interview_notes.md`.
- Phase 2: price forecasting (and use the rolling horizon in phase 2 backtests).

## 2026-12-02 — Session 2: price-taker check and revenue context

**Done**
- `load_eco2mix_hourly` (ODRÉ eCO2mix, consolidated + real-time), `bvf/price_impact.py` (within-day slope; fleet competitive equilibrium with tangent-linearised quadratic term), `scripts/estimate_price_impact.py`, 3 new tests.
- Slope of day-ahead price on residual load: 5.3 €/MWh per GW (4.0–7.4 by year).
- Fleet of 1.6 GW (French fleet end 2025, RTE) doing day-ahead arbitrage with perfect foresight: 66–80% of price-taker revenue per MW; mean daily spread −9% to −18%.
- README: price-taker section, revenue-stack comparison (Modo Energy via Solmeria: aFRR ≈ 75% of a 2 h battery's gross revenue, day-ahead ≈ 16%), limitations rewritten.

**Notes**
- Clean Horizon's French storage index PDF could not be read (no PDF renderer on this machine); not cited.

**Next**
- ENTSO-E key → switch data source and cross-check.
- `docs/cv_lines.md`, `docs/interview_notes.md`.
- Phase 2.

## 2026-12-02 — Session 2 (cont.): phase 2 first results

**Done**
- Information set for forecasting checked (`assumptions.md`): main model uses only past prices + calendar; RTE J-1 load forecast and ENTSO-E load/wind/solar forecasts excluded for now (look-ahead risk / unverified).
- `features.py`, `forecast.py` (persistence, seasonal naive, LightGBM with monthly expanding-window retraining), leakage tests (features of D unchanged when prices from D onward change; month-M forecasts unchanged when month-M targets change).
- `scripts/run_forecast.py`, `scripts/run_forecast_backtest.py` (backtest + noise experiment), accuracy-vs-value figure, README phase 2 section.

**Findings (2024-01 to 2026-11, 1,061 days)**
- LightGBM MAE 21.7 vs persistence 23.6 €/MWh; 79% vs 70% of perfect foresight; ≈ 3,350 €/MW/yr per €/MWh of MAE.
- Independent noise at MAE 24 keeps only 25%; daily level error at MAE 47 keeps 98%: intraday shape, not MAE, drives value.

**Next**
- Shape-aware evaluation metric (e.g. rank correlation within the day, top/bottom-k hit rate) and possibly a shape-focused training target.
- Add fundamentals with verified publication times (ENTSO-E load forecast once the key arrives); labelled look-ahead sensitivity with RTE J-1.
- Rolling-horizon version of the forecast backtest (needs a D+1 forecast).
- `docs/cv_lines.md`, `docs/interview_notes.md`.

## 2026-12-02 — Session 2 (cont.): phase 2 extensions

**Done**
- ENTSO-E API approved; key not yet in `.env` (user will add it). Wrote `load_entsoe` (monthly CSV cache, key read from `.env`) and `scripts/compare_price_sources.py` (hour-by-hour check of Energy-Charts vs ENTSO-E). **Both untested until the key is set.**
- `bvf/metrics.py`: shape MAE, within-day rank correlation, extreme-period hit rate (k = periods to fill the battery); 4 tests.
- Load-forecast features (`LOAD_FEATURES`, aligned by UTC hour to avoid DST ambiguity; 1 test) and `run_forecast.py --load-source {rte_j1, entsoe}`; RTE J-1 (`prevision_j1`, ODRÉ) used as a labelled look-ahead sensitivity.
- `run_forecast_backtest.py`: daily metrics, metric-vs-regret correlations, 48 h rolling horizon with forecasts (D+1 half repeats the forecast of D).
- README phase 2 rewritten; model.md has the math for all three extensions. 50 tests pass.

**Findings (2024-01 to 2026-11, 1,061 days)**
- Shape MAE: LightGBM 14.0, persistence 17.5, seasonal naive 18.6 (matches revenue ranking better than MAE).
- Spearman with regret as a share of the day's PF revenue: rank correlation −0.63, hit rate −0.41, MAE 0.13, shape MAE 0.07. In euros, regret mostly tracks volatility.
- RTE J-1 load forecast adds nothing (79.1% vs 79.0% of PF), despite possible look-ahead.
- Rolling horizon: LightGBM 61.2k €/MW/yr (83% of rolling PF 73.8k), +15.7% vs daily. Rolling persistence/PF reproduce phase 1 on 1,057/1,061 days.

**Next**
- When the key is in `.env`: `python scripts/compare_price_sources.py`, then `python scripts/run_forecast.py --load-source entsoe`.
- Optional: train on a shape-aware target (e.g. demeaned prices) and see if rank correlation improves.
- `docs/cv_lines.md`, `docs/interview_notes.md`.

## 2026-12-02 — Session 3: ENTSO-E check, phase 3 start

**Done**
- ENTSO-E key in `.env` (user). `compare_price_sources.py`: Energy-Charts = ENTSO-E on all 64,899 periods 2023-01..2026-11 (2026-11-21 missing in both). `.env` read with utf-8-sig (Notepad BOM).
- Installed juliaup (winget) + Julia 1.13.4; `julia/` project with JuMP 1.32, HiGHS, CSV, DataFrames (Manifest committed). `pypdf` added to the bvf env (to read the NEA/EPRI PDF; not in environment.yml).
- `julia/src/battery.jl` + 9 tests; `compare_battery.jl`: identical to Pyomo on 1,427 days. `docs/julia_primer.md`.
- Phase 3 maths in `model.md`; inputs in `assumptions.md`; France costs transcribed to `config/costs_nea_cge2025.csv` (components add up to LCOE).
- `prepare_system_data.py` (2024: 440 TWh, peak 85 GW, wind CF 22.7%, solar CF 12.7%), `julia/src/capacity.jl`, `run_scenarios.jl` (14 nuclear levels, ~10 min), phase 3 figure + README section.

**Findings (v1, 2024 weather/demand, no interconnection)**
- Least cost at 61.4 GW nuclear (all LTO), 47.6 USD/MWh; within 1%: 60 and 61.4 GW of the grid tested. EPR2, PV and batteries never built.
- Battery value 49–88k USD/MW/yr, 61–99% from 24 scarcity hours at the 4,000 cap.

**Next**
- ENTSO-E load-forecast model (running), then README phase 2 update.
- Phase 3 v2: offshore wind profile (ENTSO-E actual generation per type), interconnection (at least a simple import/export with neighbours' prices or a capacity limit), pumped storage (sourced), 2035 demand (RTE Bilan prévisionnel, to verify), battery power/energy cost split (NREL ATB spreadsheet or Cole et al. 2025), VoLL / scarcity sensitivity, weather year 2023.
- Posy2.jl cross-check (separate Julia environment to avoid dependency conflicts).
- `docs/cv_lines.md`, `docs/interview_notes.md`.

## 2026-12-02 — Session 3 (cont.): phase 3 v2 and Posy2 cross-check

**Done**
- `scripts/prepare_trade_data.py`: ENTSO-E neighbour prices (BE, DE-LU, CH, IT-North, ES), total commercial schedules on six borders (incl. GB), offshore wind (B18) and capacity, eCO2mix pumped storage. Net exports add up to 89.1 TWh in 2024. Offshore has a 20-hour ENTSO-E gap (27–28 Dec 2024, filled linearly); December offshore is queried in two halves (entsoe-py concat bug).
- `capacity.jl` v2: price-taker trade with observed border maxima, GB fixed, existing pumped storage (5.06 GW, 446 GWh implied, round trip 0.89 — upper bound, mixed plants), offshore wind candidate, battery power and energy sized separately (NREL split), 2035 demand 580 TWh. `run_scenarios.jl`: three cases × ten nuclear levels (~2 h).
- Installed Julia 1.12 via juliaup (Posy2 needs 1.11–1.12); `julia/posy/` project with Posy2 0.2.0 and Nosy. `cross_check.jl` rebuilds the 2035 system with Posy2 builders.

**Findings**
- Least cost at 61.4 GW nuclear LTO in all three cases; nothing else within 1% (60 GW: +1.2 to +2.3%). No batteries, PV or EPR2 built.
- Battery value: 42–51k USD/MW/yr (2035, trade), 46–76k (2035, no trade, 70–91% from scarcity hours), 33–40k (2024 demand, trade).
- Posy2: first comparison 0.2–0.3% apart, only with trade. Cause: Nosy integrates a flow as linear between steps, so cross-border flows are priced at (p[h-1]+p[h])/2 (plus cent rounding). Our model with that price convention matches Posy2 to within 2e-6 on four nuclear levels.

**Next**
- Sensitivities: VoLL / scarcity price, weather year 2023, a trade limit (France as price-maker is out of scope; maybe cap net imports).
- `docs/cv_lines.md`, `docs/interview_notes.md`.

## 2026-12-03 — Session 4: phase 3 v3 (weather years, neighbours that react)

**Done**
- Currency fix: neighbour prices and the price cap were EUR used as USD. Now converted with the ECB annual average USD/EUR (fetched and cached by `prepare_trade_data.py`).
- Price-responsive trade in `capacity.jl`: p = p_obs - s (n - n_obs), four tranches each side of the observed net export; s = 0 gives v2 exactly (checked to 1e-13). `scripts/estimate_neighbour_slopes.py`: within-day OLS of neighbour price on residual load (2024 ENTSO-E forecasts, day fixed effects); treated as an upper bound and run at 0, 0.5 and 1 times the estimate.
- Weather years 2023 and 2025 (system and trade inputs). 2023 offshore filled from national wind for 3,993 hours. ENTSO-E downloads were slow (~1 min per request); a parallel prefetch of the monthly cache helped.
- `run_scenarios.jl <year> <case> [mult]`, one CSV per setting in `results/capacity/`; `make_figures.py` concatenates them and draws `fig_capacity_robustness.png`. Posy2 cross-check rerun: own model 0.2-0.4% cheaper, within 2e-6 with Nosy's trade convention.

**Findings**
- 61.37 GW (existing fleet, LTO) is least cost in all seven settings; nuclear left free always stops there. 60 GW: +0.9 to +1.5% (2035), +2.4% (2024 demand).
- The neighbour slope changes the rest of the mix: at 61.37 GW, imports 104 -> 52 TWh and onshore wind 27.7 -> 44.8 GW from s=0 to s=1; cost 43.2 -> 46.5 USD/MWh.
- 2023 weather (low nuclear availability) needs 73 GW onshore, 12 GW PV, 22 GW gas. 2025 needs 23 GW gas.
- Battery value with trade 24-41k USD/MW/yr, no trade 48-73k (73-84% from scarcity hours). No batteries built.

**Next**
- `docs/cv_lines.md`, `docs/interview_notes.md`; aFRR value (phase 1 extension); README cleanup.

## 2026-12-03 — Session 4 (cont.): presentation and aFRR

**Done**
- GitHub Actions workflow (pytest via micromamba, Julia tests) and README badge (badge turns green after the first push).
- README cut from 300 to about 125 lines: summary, key tables and figures first; full results moved to `docs/results_phase1.md`, `results_phase2.md`, `results_phase3.md`.
- `docs/cv_lines.md` and `docs/interview_notes.md`.
- aFRR extension (model.md extension E): `scripts/prepare_afrr_data.py` (ENTSO-E 17.1.B/C, aFRR, daily contracts, June 2024 to November 2026), `src/bvf/afrr.py` (+4 tests), `scripts/run_afrr.py` (~10 min). ENTSO-E prices are per MW and per market time unit (30 min until 2024, 15 min from 2025): converted to EUR/MW/h, evidence in assumptions.md.

**Findings**
- Persistence, day-ahead + aFRR: 270–560k EUR/MW/yr vs 37–73k day-ahead only; the battery mostly stops arbitraging at H <= 1 h.
- H (holding time) is unverified: H = 2 h gives 212k of aFRR revenue in 2026, close to Modo's 192k benchmark; H = 1 h gives 338k.
- Upward aFRR capacity price fell from 42 (Sep 2024) to 10 EUR/MW/h (Nov 2026).

**Next**
- Push (after the user's OK) and check that CI passes.
- Verify H in RTE's rules; activation energy; fleet effect on aFRR prices.

## 2026-12-04 — Session 5: reserve requirement in the capacity model (v4)

**Done**
- Maths in model.md (v4): hourly up/down requirement R; providers: battery and pumped storage (power headroom, energy for 1 h of activation), lakes (headroom), nuclear and gas as spinning reserve (share of output, 5% / 10%), or a storage-and-lakes-only case.
- `add_reserves!` in `capacity.jl` (off when R = 0, so earlier results are unchanged); Julia test on a 48-hour toy system; `julia/scripts/run_reserves.jl`; 7 runs (R = 0, 1, 3, 6 GW x two provider sets), 7-25 min each, four in parallel.

**Findings**
- R = 1 GW (about today's aFRR): no batteries. R = 3: 0.3-1.6 GW; R = 6: 3.3-4.7 GW, all about one-hour.
- Model reserve prices 4-7 USD/MW/h on average, zero in most hours: much lower than the real aFRR auction (no unit commitment, perfect foresight).
- Cost +2.2% at most.

**Next**
- Push after the user's OK. Possible: nuclear free with reserves, unit commitment, other weather years.

## 2026-12-04 — Session 5 (cont.): aFRR holding time and revenue figure

**Done**
- RTE rules read (pypdf on the downloaded PDFs): the aFRR storage certification template (draft, 7 April 2025) has no fixed duration; the battery must deliver over the whole programming period and can only rebalance through programming (programming step + neutralisation delay). CRE 2025-198: neutralisation delay stays 60 min until January 2029. Programming step 1 h -> 15 min on 27 January 2026 (Modo). Base case H = 2 h before, 1.25 h after ("rules" in `run_afrr.py`).
- `fig_revenue_stack.png`: day-ahead only vs day-ahead + aFRR (2025, 2026) vs the Modo/Solmeria benchmark; in the README.

**Findings**
- Rules case: 284k (2024 H2), 273k (2025), 328k (2026) EUR/MW/yr; aFRR capacity 287k in 2026 vs benchmark 192k.

