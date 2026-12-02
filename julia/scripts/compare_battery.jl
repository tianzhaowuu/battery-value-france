# Solve every day's perfect-foresight MILP in JuMP and compare with Python/Pyomo.
#
# Usage (from the repository root, after `python scripts/export_prices.py`
# and `python scripts/run_backtest.py`):
#     julia --project=julia julia/scripts/compare_battery.jl
# Writes results/julia_vs_python_battery.csv (one row per year).

using CSV, DataFrames, Dates, Printf
include(joinpath(@__DIR__, "..", "src", "battery.jl"))

const ROOT = normpath(joinpath(@__DIR__, "..", ".."))

function main()
    prices = CSV.read(joinpath(ROOT, "data", "processed", "day_ahead_prices.csv"), DataFrame)
    python = CSV.read(joinpath(ROOT, "results", "backtest_daily.csv"), DataFrame)
    python = python[python.strategy .== "perfect_foresight", [:day, :revenue_eur]]
    rename!(python, :revenue_eur => :python_eur)

    b = BatteryParams()
    rows = DataFrame(day=Date[], julia_eur=Float64[])
    elapsed = @elapsed for g in groupby(prices, :day)
        r = optimise_day(g.price_eur_mwh, first(g.dt_hours), b)
        push!(rows, (first(g.day), r.objective))
    end

    both = innerjoin(rows, python, on=:day)
    both.abs_diff = abs.(both.julia_eur .- both.python_eur)
    both.year = year.(both.day)
    summary = combine(groupby(both, :year),
        nrow => :days,
        :python_eur => sum => :python_eur,
        :julia_eur => sum => :julia_eur,
        :abs_diff => maximum => :max_abs_diff_eur)
    CSV.write(joinpath(ROOT, "results", "julia_vs_python_battery.csv"), summary)
    show(summary; allrows=true)
    println()
    @printf("%d days solved in %.1f s; largest daily difference %.4f EUR\n",
            nrow(rows), elapsed, maximum(both.abs_diff))
end

main()
