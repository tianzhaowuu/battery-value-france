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
| ODRÉ eCO2mix (`odre.opendatasoft.com`, dataset `eco2mix-national-cons-def`) | Load and generation by source | No key. | Endpoint reachable (HTTP 200); content not yet inspected. | 2026-12-01 |

## Parameters

| Parameter | Value | Source | Verified on |
|---|---|---|---|
