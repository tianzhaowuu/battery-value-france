# What is a battery worth in France?

*From day-ahead trading backtests to 2035 power-mix scenarios.*

> **Status: work in progress.** Nothing below is a result yet.

## Plan

1. **Battery arbitrage backtest** — how much a 1 MW / 2 MWh battery could have earned on the French day-ahead market since 2023 with perfect foresight, and what share of that upper bound is reachable using only information available before gate closure.
2. **Price forecasting and the value of accuracy** — schedule on forecast prices, settle on actual prices, and measure how much each €/MWh of forecast error is worth.
3. **System view** — a French capacity-expansion and hourly dispatch model in Julia/JuMP, cross-checked against the open-source NEA model Posy2.jl.

## Reproduce

```powershell
conda env create -f environment.yml
conda activate bvf
pip install -e .
pytest
```

## Author

Tianzhao Wu

## License

MIT — see [LICENSE](LICENSE).
