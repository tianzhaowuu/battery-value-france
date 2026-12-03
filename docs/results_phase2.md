# Phase 2 — Price forecasting and the value of accuracy: detailed results

Test period 2024-01 to 2026-11 (1,061 days). Each forecast schedules the battery (daily MILP, 50% SOC at midnight) and is settled at actual prices. LightGBM uses **only past prices and calendar features**, all published before gate closure, and is retrained every month on all earlier data (expanding window). Load and wind/solar forecasts are left out of the main model until their publication times are verified; a load forecast is tested separately below ([`docs/model.md`](model.md), phase 2).

| Forecast | MAE (€/MWh) | Revenue (€/MW/yr) | Share of perfect foresight | Revenue in negative-price periods |
|---|---|---|---|---|
| Perfect foresight | 0 | 67,043 | 100% | 4.2% |
| **LightGBM** | **21.7** | **52,934** | **79%** | 4.6% |
| Persistence (D-1) | 23.6 | 46,852 | 70% | 5.2% |
| Seasonal naive (D-7) | 35.1 | 46,645 | 70% | 4.6% |

MAE is the mean of daily MAEs. Source: [`results/forecast_value.csv`](../results/forecast_value.csv), by year: [`results/forecast_backtest_by_year.csv`](../results/forecast_backtest_by_year.csv), accuracy: [`results/forecast_accuracy.csv`](../results/forecast_accuracy.csv).

**What is 1 €/MWh of MAE worth?** Moving from persistence to LightGBM lowers MAE by 1.8 €/MWh and adds 6,081 €/MW/yr, i.e. **≈ 3,350 €/MW/yr per €/MWh of MAE**. But MAE is a poor guide to value:

![Accuracy vs value](../results/fig_accuracy_vs_value.png)

- Adding *independent* noise to actual prices destroys value fast: at an MAE of 24 €/MWh the battery keeps only 25% of perfect foresight (≈ 2,700 €/MW/yr lost per €/MWh between MAE 8 and 16).
- Adding *one level error per day* to actual prices costs almost nothing, even at MAE 47 €/MWh (98%), because arbitrage only depends on price differences within the day.
- Real forecasts sit in between: persistence and seasonal naive have very different MAEs (23.6 vs 35.1) but earn the same. What matters is getting the **intraday shape** right, especially which hours are cheapest and most expensive; a forecast should be judged on that, not on MAE.

Negative prices: LightGBM is not more accurate than persistence in negative-price periods (MAE 20.8 vs 20.1 €/MWh); its gain comes from the rest of the day. Source: [`results/noise_experiment.csv`](../results/noise_experiment.csv).

## Measuring the shape of the forecast

Three metrics that ignore the daily level ([`docs/model.md`](model.md)): **shape MAE** (MAE after removing each day's mean), **rank correlation** within the day, and **extreme-period hit rate** (share of the 2 h cheapest and 2 h most expensive actual periods that the forecast also puts there).

| Forecast | MAE | Shape MAE | Rank correlation | Extreme-period hit rate | Share of perfect foresight |
|---|---|---|---|---|---|
| LightGBM | 21.7 | 14.0 | 0.84 | 54% | 79% |
| Persistence (D-1) | 23.6 | 17.5 | 0.76 | 49% | 70% |
| Seasonal naive (D-7) | 35.1 | 18.6 | 0.78 | 46% | 70% |

Daily means, 1,061 days. The shape metrics put persistence and seasonal naive close together, as their revenues are; MAE does not.

Which metric explains the revenue lost on a given day (regret = perfect-foresight revenue − realised revenue)? Spearman correlation over all 5,305 (day, forecast) pairs (five forecasts, including the two load-forecast variants below):

| Metric | vs. regret in € | vs. regret as share of that day's perfect-foresight revenue |
|---|---|---|
| MAE | 0.42 | 0.12 |
| Shape MAE | 0.52 | 0.06 |
| Rank correlation | −0.41 | **−0.62** |
| Extreme-period hit rate | −0.35 | −0.41 |

Regret in euros mostly tracks how volatile the day is (volatile days have large errors and large spreads to lose). Once that is removed, **rank correlation is the best single predictor of how much of the day's value a forecast captures**, and plain MAE says almost nothing. Source: [`results/metric_vs_regret.csv`](../results/metric_vs_regret.csv), [`results/forecast_value.csv`](../results/forecast_value.csv).

## Does a load forecast help?

Adding a load forecast for day D (value per hour, daily mean, min, max) to LightGBM changes almost nothing:

| Load forecast added | MAE (€/MWh) | Share of perfect foresight | Rolling 48 h (€/MW/yr) |
|---|---|---|---|
| None (main model) | 21.7 | 79.0% | 61,225 |
| ENTSO-E day-ahead total load forecast (due 2 h before gate closure) | 21.9 | 78.9% | 61,135 |
| RTE J-1 forecast (look-ahead sensitivity: RTE updates it during the day) | 21.9 | 79.1% | 61,285 |

Recent prices and the calendar already carry most of the load signal. Source: [`results/forecast_value.csv`](../results/forecast_value.csv), [`results/forecast_rolling_value.csv`](../results/forecast_rolling_value.csv).

## Forecasts in the rolling horizon

The same forecasts in the 48 h rolling horizon (SOC carried over, terminal value of stored energy; the D+1 half of the window repeats the forecast of D):

| Forecast | Daily, 50% SOC at midnight (€/MW/yr) | Rolling 48 h (€/MW/yr) | Gain | Share of rolling perfect foresight |
|---|---|---|---|---|
| Perfect foresight | 67,043 | 73,844 | +10.1% | 100% |
| **LightGBM** | 52,934 | **61,225** | +15.7% | **83%** |
| Persistence (D-1) | 46,852 | 53,365 | +13.9% | 72% |
| Seasonal naive (D-7) | 46,645 | 53,501 | +14.7% | 72% |

The best tradable setup in this project, LightGBM with a rolling horizon, earns about **61k €/MW/yr** from day-ahead arbitrage over 2024–2026, 83% of the rolling perfect-foresight bound. Check: rolling persistence and perfect foresight reproduce phase 1's rolling results on 1,057 of 1,061 days; the other 4 differ only because the series start and data gaps differ. Source: [`results/forecast_rolling_value.csv`](../results/forecast_rolling_value.csv).

[Back to the README](../README.md)
