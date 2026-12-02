# Phase 3: least-cost French system for a range of nuclear capacities.
#
# Usage (from the repository root, after `python scripts/prepare_system_data.py --year 2024`):
#     julia --project=julia julia/scripts/run_scenarios.jl
# Writes results/capacity_scenarios.csv (one row per scenario) and
# data/processed/capacity_prices_2024.csv (hourly prices, not committed).

using CSV, DataFrames, Printf
include(joinpath(@__DIR__, "..", "src", "capacity.jl"))
include(joinpath(@__DIR__, "..", "src", "battery.jl"))

const ROOT = normpath(joinpath(@__DIR__, "..", ".."))
const YEAR = 2024
const NUCLEAR_GW = [nothing, 0, 10, 20, 30, 40, 50, 55, 57.5, 60, 61.37, 65, 70, 80]

"Price-taker value of the phase 1 battery (1 MW / 2 MWh, daily MILP, no degradation cost)."
function battery_value(prices::Vector{Float64}, days::Vector{String})
    b = BatteryParams(degradation_cost_eur_per_mwh=0.0)
    total, scarcity = 0.0, 0.0
    for day in unique(days)
        idx = findall(==(day), days)
        r = optimise_day(prices[idx], 1.0, b)
        total += r.objective
        net = r.discharge .- r.charge
        scar = prices[idx] .>= VOLL - 1e-6
        scarcity += sum(prices[idx][scar] .* net[scar])
    end
    return total, scarcity
end

function main()
    d = load_system(joinpath(ROOT, "data", "processed", "system_$(YEAR).csv"),
                    joinpath(ROOT, "config", "costs_nea_cge2025.csv"))
    days = string.(CSV.read(joinpath(ROOT, "data", "processed", "system_$(YEAR).csv"), DataFrame).day)
    existing = 61370.0  # end-2024 installed nuclear (ODRE), the LTO ceiling
    demand_mwh = sum(d.demand)
    rows = DataFrame()
    prices = DataFrame(time_utc=d.time_utc)
    for n in NUCLEAR_GW
        name = n === nothing ? "nuclear_free" : @sprintf("nuclear_%g_gw", n)
        t = @elapsed r = solve_and_report(build_model(d; nuclear_mw=(n === nothing ? nothing : 1000.0 * n),
                                                      existing_nuclear_mw=existing), d)
        p = r.prices
        spread = [maximum(p[findall(==(dy), days)]) - minimum(p[findall(==(dy), days)]) for dy in unique(days)]
        bv, bv_scarcity = battery_value(p, days)
        row = (scenario=name,
               nuclear_gw=(r.capacity_mw["nuclear_lto"] + r.capacity_mw["nuclear_new"]) / 1000,
               nuclear_lto_gw=r.capacity_mw["nuclear_lto"] / 1000, nuclear_new_gw=r.capacity_mw["nuclear_new"] / 1000,
               onshore_wind_gw=r.capacity_mw["onshore_wind"] / 1000, solar_pv_gw=r.capacity_mw["solar_pv"] / 1000,
               ccgt_gw=r.capacity_mw["ccgt"] / 1000, ocgt_gw=r.capacity_mw["ocgt"] / 1000,
               battery_gw=r.battery_mw / 1000,
               system_cost_bn_usd=r.total_cost / 1e9, cost_usd_per_mwh_demand=r.total_cost / demand_mwh,
               gas_twh=(r.generation_mwh["ccgt"] + r.generation_mwh["ocgt"]) / 1e6,
               unserved_gwh=r.unserved_mwh / 1e3, curtailed_twh=r.curtail_mwh / 1e6,
               co2_mt=r.emissions_t / 1e6,
               price_mean=sum(p) / length(p), price_median=sort(p)[length(p) ÷ 2 + 1],
               hours_at_voll=count(>=(VOLL - 1e-6), p), hours_below_1=count(<(1.0), p),
               mean_daily_spread=sum(spread) / length(spread),
               battery_value_usd_per_mw_yr=bv * 8760 / length(p),
               battery_value_scarcity_share=bv > 0 ? bv_scarcity / bv : 0.0,
               solve_s=t)
        push!(rows, row)
        prices[!, name] = p
        @printf("%-16s nuclear %5.1f GW  wind %5.1f  PV %5.1f  gas %5.1f  bat %4.1f GW  cost %6.2f USD/MWh  battery %7.0f USD/MW/yr (%.0f s)\n",
                name, row.nuclear_gw, row.onshore_wind_gw, row.solar_pv_gw, row.ccgt_gw + row.ocgt_gw,
                row.battery_gw, row.cost_usd_per_mwh_demand, row.battery_value_usd_per_mw_yr, t)
    end
    best = minimum(rows.system_cost_bn_usd)
    rows.within_1pct_of_min = rows.system_cost_bn_usd .<= 1.01 * best
    CSV.write(joinpath(ROOT, "results", "capacity_scenarios.csv"), rows)
    CSV.write(joinpath(ROOT, "data", "processed", "capacity_prices_$(YEAR).csv"), prices)
end

main()
