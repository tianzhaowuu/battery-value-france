# Assumptions and sources

Every market rule, data-publication time and parameter value used in the code is listed here with its source.

## Market rules

| Topic | Assumption | Source | Verified on |
|---|---|---|---|
| Day-ahead time resolution | SDAC switched from 60-min to 15-min market time unit on trading day 2025-09-30, i.e. **first 15-min delivery day is 2025-10-01**. Originally planned for 2025-06-11, postponed on 2025-05-14. | [NEMO Committee: "15 minute MTU in SDAC was implemented"](https://nemo-committee.eu/assets/files/15-minute-mtu-in-sdac-was-implemented.pdf); [OTE: MCSC confirms go-live for delivery day 1 Oct 2025](https://www.ote-cr.cz/en/about-ote/ote-news/market-coupling-steering-committee-confirms-go-live-of-15-minute-mtu-in-sdac-on-trading-day-30-september-2025-for-delivery-day-1-october-2025); [GME: go-live rescheduled](https://gme.mercatoelettrico.org/Portals/0/Documents/en-US/20250513_SDAC%2015-Minute%20Market%20Time%20Unit%20(MTU)%20Go-Live%20Date.pdf). Also confirmed empirically in Energy-Charts data (below). | 2026-12-01 |
| Gate closure | Day-ahead (SDAC) gate closure for delivery day D is D-1 12:00 CET/CEST. | [Nord Pool / BSP Southpool day-ahead timeline](https://bsp-southpool.com/day-ahead-market.html); [EPEX SPOT Day-Ahead MRC processes (2019)](https://www.epexspot.com/sites/default/files/download_center_files/Day-Ahead%20MRC%20Processes%20(02.07.2019).pdf) | 2026-12-01 |
| Price publication | Preliminary results ~12:45, final results 12:57 on D-1 (2019 EPEX document; no newer restatement found). The code conservatively treats prices of day X as public at **13:00 on X-1**. Prices of D-1 (public at D-2 13:00) are therefore usable for D; prices of D are not. | [EPEX SPOT Day-Ahead MRC processes (2019)](https://www.epexspot.com/sites/default/files/download_center_files/Day-Ahead%20MRC%20Processes%20(02.07.2019).pdf); [SDAC fallback manual, applicable from 2025-09-30](https://www.epexspot.com/sites/default/files/download_center_files/sdac-fallback-manual.pdf) | 2026-12-01 |
| DST days | Delivery days are defined in Europe/Paris; spring-forward day has 23 hourly periods, fall-back day 25. | Confirmed empirically: FR prices on 2023-03-26 have 23 hourly values, on 2023-10-29 have 25. | 2026-12-01 |

## Data sources

| Source | What | Access | Notes | Verified on |
|---|---|---|---|---|
| ENTSO-E Transparency Platform RESTful API | Day-ahead prices, load forecasts | Free. Register on the platform and verify the account by email; then email transparency@entsoe.eu with subject "RESTful API access" and the registered email in the body; access granted within ~3 working days; then generate the token under "My Account". Requests without a valid token return HTTP 401. | [ENTSO-E help center](https://transparencyplatform.zendesk.com/hc/en-us/articles/12845911031188) | 2026-12-01 |
| Energy-Charts API (`https://api.energy-charts.info/price?bzn=FR&start=YYYY-MM-DD&end=YYYY-MM-DD`) | FR day-ahead prices, EUR/MWh, timestamps as unix seconds (UTC) | No key. License CC BY 4.0, data via Bundesnetzagentur / SMARD.de (as stated in the response's `license_info`). | Tested: returns hourly values before 2025-10-01 and 15-min values from 2025-10-01. Some requests were very slow (one timed out after 150 s, another took 63 s), others answered in < 1 s; the downloader needs long timeouts, retries and caching. Fallback only; ENTSO-E remains the primary source. | 2026-12-01 |
| ODRÉ eCO2mix (`odre.opendatasoft.com`, datasets `eco2mix-national-cons-def` to 2026-08-31 and `eco2mix-national-tr` after) | National load, wind and solar, MW | No key; CSV export endpoint. | Source alternates 15-min rows with values and blank rows and repeats some timestamps; blanks and duplicates are dropped, then averaged to hours (UTC). | 2026-12-02 |

## Parameters

| Parameter | Value | Source | Verified on |
|---|---|---|---|
| Degradation cost $c^{deg}$ | **4 €/MWh of throughput, charged on both charge and discharge** (≈ 8 €/MWh per MWh discharged). Sensitivity: 0, 2, 4, 8. | Schaurecker, Wozabal, Löhndorf, Staake, *High-frequency intraday trading for battery storages*, Applied Energy (2026) 128550, [arXiv:2504.06932](https://arxiv.org/abs/2504.06932), §4.1: linear degradation cost of 4 €/MWh, motivated by a ~60 k€/MWh 2030 replacement cost (Goldman Sachs 2023), a 10-year warranty and ~2 cycles/day; their Table 3 sweeps 0/2/4/8. Cross-check of the arithmetic (ours): 60,000 € / (10 × 365 × 2 cycles) ≈ 8.2 € per full cycle of 1 MWh, and one full cycle has 2 MWh of throughput (1 in, 1 out) → ≈ 4.1 €/MWh per direction. The paper's text is not fully consistent about the direction convention, so we state ours explicitly. | 2026-12-01 |
| SOC bounds | 0–100% of capacity | User decision (default) | 2026-12-01 |
| Round-trip efficiency | 90% (sensitivity 85–95%) | Project brief; to be compared with a published value later | — |

## Market context

| Topic | Value | Source | Verified on |
|---|---|---|---|
| Battery capacity in France | 1.6 GW in service on 2025-12-31, about a third connected to the transmission grid; no GWh figure given. Connection queue about 14 GW at end 2025. | [RTE, Bilan électrique 2025 — Generation](https://analysesetdonnees.rte-france.com/en/annual-review-2025/generation) | 2026-12-02 |
| Revenue stack of a 2 h battery in France | €328k/MW gross over the twelve months to ~October 2026: aFRR capacity 192, aFRR energy 54, FCR 24, day-ahead 54, intraday 4 (k€/MW); capacity mechanism ≈ 9. Gross, before aggregator fees (~15%) and opex. The page does not say whether figures are modelled or observed, and its period labels are slightly inconsistent. | [Solmeria, *BESS revenues in France* (2026)](https://solmeria.co/en/studies/standalone-bess-france-2026/france-bess-revenues-afrr), citing Modo Energy's France benchmark (Nov 2026) | 2026-12-02 |

## Phase 2: forecast information set

| Data | Publication | Used? | Source | Verified on |
|---|---|---|---|---|
| ENTSO-E day-ahead total load forecast | No later than 2 h before day-ahead gate closure, "updated when significant changes occur" | Not yet: downloader ready (`load_entsoe`, `run_forecast.py --load-source entsoe`), waiting for the API key; the stored value may be a later update | [Regulation (EU) 543/2013, Art. 6.1(b)](https://eur-lex.europa.eu/eli/reg/2013/543/oj) | 2026-12-02 |
| RTE eCO2mix "prévision J-1" (load) | Available from midnight before the day, updated several times a day; no single publication time | Only as a labelled look-ahead sensitivity (model `lightgbm_rte_load`), not in the main model. ODRÉ field `prevision_j1` exists in both eco2mix-national-cons-def and eco2mix-national-tr (checked via the dataset API, 2026-12-02) | [RTE consumption forecast](https://www.services-rte.com/en/view-data-published-by-rte/consumption-forecast.html); [ODRÉ eco2mix-national-tr](https://odre.opendatasoft.com/explore/dataset/eco2mix-national-tr/) | 2026-12-02 |
| Wind and solar day-ahead forecasts (ENTSO-E) | Not verified (the brief's recollection: 18:00 D-1, i.e. after gate closure) | No | — | — |

## Phase 3: capacity-expansion inputs

| Item | Value used | Source | Verified on |
|---|---|---|---|
| Generation costs | France rows of the NEA/EPRI tables, transcribed in [`config/costs_nea_cge2025.csv`](../config/costs_nea_cge2025.csv) with table and PDF page for each row: nuclear LTO (Table 3.4), new nuclear EPR2 near-term (Table 3.2), onshore wind (3.9), offshore wind (3.10), solar PV (3.11), CCGT (3.21), OCGT (3.23), 4 h Li-ion battery (3.13). Components add up to the report's LCOE for every row (largest gap 0.43 USD/MWh, battery). | OECD NEA & EPRI, [*The Costs of Generating Electricity 2025*](https://oecd-nea.org/jcms/pl_121713/the-costs-of-generating-electricity-2025) | 2026-12-02 |
| Discount rate, lifetimes, carbon price | 5% real for all technologies; lifetimes 60 y nuclear new build, 30 y wind/PV/gas, 20 y battery, LTO +20 y (France); carbon cost at USD 50/tCO2. Fuel costs: OECD Europe regional defaults (CCGT 60.00, OCGT 89.19 USD/MWh of electricity). | Same report, chapter 2 (PDF pp. 30–38) | 2026-12-02 |
| Currency | USD as published; the report's text does not state a price year in the sections read. Model prices are in USD/MWh and are not converted to EUR. | Same report | 2026-12-02 |
| Battery | 85% round trip, 4 h duration, cost per kW of a 4 h system. The report gives no split between power and energy costs; NREL ATB 2025 gives a formula (pack cost × duration + balance-of-system) but its figures are in a spreadsheet not yet read. v1 therefore fixes the duration at 4 h. | NEA/EPRI Table 3.13 and PDF p. 37; [NREL ATB 2025](https://atb.nlr.gov/electricity/2025/utility-scale_battery_storage) | 2026-12-02 |
| Cost of unserved energy | 4,000 per MWh: the reference harmonised maximum clearing price of SDAC | [ACER Decision 02/2026](https://www.acer.europa.eu/sites/default/files/documents/Individual%20Decisions/ACER-Decision-02-2026-harmonised-clearing-prices-day-ahead.pdf) | 2026-12-02 |
| Demand, nuclear, wind, solar, hydro (hourly, 2024) | eCO2mix `consommation`, `nucleaire`, `eolien`, `solaire`, `hydraulique_fil_eau_eclusee`, `hydraulique_lacs` (half-hourly averaged to hours) | [ODRÉ eco2mix-national-cons-def](https://odre.opendatasoft.com/explore/dataset/eco2mix-national-cons-def/) | 2026-12-02 |
| Installed capacity (end of year) | Nuclear 61.37 GW (2023 and 2024), wind 22.69 → 24.49 GW, solar 19.40 → 24.50 GW (2023 → 2024); interpolated linearly through the year to compute capacity factors. National wind includes offshore, so offshore wind is not offered in v1 (no separate hourly profile yet). | [ODRÉ parc-prod-par-filiere](https://odre.opendatasoft.com/explore/dataset/parc-prod-par-filiere/) | 2026-12-02 |
| NEA models | Posy2.jl (v0.2.0) and Nosy.jl (v0.3.0) are registered in the Julia General registry; code at github.com/oecd-nea. The original POSY is also on NEA's GitLab (git.oecd-nea.org/posy/posy, MIT). | Julia General registry (`P/Posy2`, `N/Nosy`); [POSY documentation](https://posy.io.oecd-nea.org/posy/) | 2026-12-02 |
| Near-optimal range | NEA's Swedish study reports similar system cost for 8–19 GW of nuclear around a 13 GW optimum; the exact threshold it uses was not found in the sources read. This project uses 1% above the minimum, as in the brief. | [NEA, system cost study of Sweden (2026)](https://www.oecd-nea.org/upload/docs/application/pdf/2026-03/system_cost_study_of_sweden.pdf); [Energimyndigheten news](https://www.energimyndigheten.se/en/news/2026/new-system-cost-study-on-the-development-of-swedish-nuclear-power/) | 2026-12-02 |
