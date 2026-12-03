# Phase 3: least-cost French system for a range of nuclear capacities.
#
# Usage (from the repository root, after
#     python scripts/prepare_system_data.py --year <year>
#     python scripts/prepare_trade_data.py --year <year>
#     python scripts/estimate_neighbour_slopes.py --year 2024):
#     julia --project=julia julia/scripts/run_scenarios.jl <year> <case> [slope multiplier]
# with <case> one of 2035_trade, 2035_no_trade, 2024_trade, for example
#     julia --project=julia julia/scripts/run_scenarios.jl 2024 2035_trade 1
# Writes results/capacity/<case>_<year>_s<multiplier>.csv (one row per nuclear level). The main case
# (2035_trade, 2024, multiplier 1) also writes data/processed/capacity_prices_2024.csv (not committed).

using CSV, DataFrames, Printf
include(joinpath(@__DIR__, "..", "src", "capacity.jl"))
include(joinpath(@__DIR__, "..", "src", "battery.jl"))

const ROOT = normpath(joinpath(@__DIR__, "..", ".."))
const NUCLEAR_GW = [nothing, 0, 20, 40, 50, 55, 60, 61.37, 70, 80]
const PS_POWER_MW = 5060.73  # pumped storage installed capacity reported to ENTSO-E for FR (2024)
const DEMAND_2035_TWH = 580.0  # RTE Bilan previsionnel 2025, "decarbonation rapide"
# case => (demand in TWh or nothing for the weather year's own level, trade on/off)
const CASES = Dict("2035_trade" => (DEMAND_2035_TWH, true),
                   "2035_no_trade" => (DEMAND_2035_TWH, false),
                   "2024_trade" => (nothing, true))

"Price-taker value of the phase 1 battery (1 MW / 2 MWh, daily MILP, no degradation cost)."
function battery_value(prices::Vector{Float64}, days::Vector{String}, voll::Float64)
    b = BatteryParams(degradation_cost_eur_per_mwh=0.0)
    total, scarcity = 0.0, 0.0
    for day in unique(days)
        idx = findall(==(day), days)
        r = optimise_day(prices[idx], 1.0, b)
        total += r.objective
        net = r.discharge .- r.charge
        scar = prices[idx] .>= voll - 1e-6
        scarcity += sum(prices[idx][scar] .* net[scar])
    end
    return total, scarcity
end

"Neighbour price slopes (USD/MWh per MW, in PRICE_ZONES order) from results/neighbour_price_slopes.csv."
function trade_slopes(d::SystemData, multiplier::Float64)
    multiplier == 0 && return zeros(length(PRICE_ZONES))
    s = CSV.read(joinpath(ROOT, "results", "neighbour_price_slopes.csv"), DataFrame)
    eur_per_gw = [s[findfirst(==(z), s.zone), :slope_eur_per_mwh_per_gw] for z in PRICE_ZONES]
    return multiplier .* max.(eur_per_gw, 0.0) .* d.usd_per_eur ./ 1000
end

function main(year::Int, case::String, mult::Float64)
    twh, trade = CASES[case]
    sys_csv = joinpath(ROOT, "data", "processed", "system_$(year).csv")
    d = load_system(sys_csv, joinpath(ROOT, "data", "processed", "trade_$(year).csv"),
                    joinpath(ROOT, "config", "costs_nea_cge2025.csv"); ps_power_mw=PS_POWER_MW)
    slopes = trade_slopes(d, trade ? mult : 0.0)
    @printf("%s %d slope x%g: %s USD/MWh per GW; pumped storage %.0f MW / %.0f MWh, round trip %.3f; USD/EUR %.4f\n",
            case, year, mult, join([@sprintf("%s %.2f", z, 1000s) for (z, s) in zip(PRICE_ZONES, slopes)], ", "),
            d.ps_power, d.ps_energy, d.ps_eta, d.usd_per_eur)
    days = string.(CSV.read(sys_csv, DataFrame).day)
    rows = DataFrame()
    prices = DataFrame(time_utc=d.time_utc)
    for n in NUCLEAR_GW
        o = Options(nuclear_mw=(n === nothing ? nothing : 1000.0 * n), demand_twh=twh, trade=trade, trade_slope=slopes)
        name = n === nothing ? "nuclear_free" : @sprintf("nuclear_%g_gw", n)
        t = @elapsed r = solve_and_report(build_model(d, o), d, o)
        p = r.prices
        spread = [maximum(p[findall(==(dy), days)]) - minimum(p[findall(==(dy), days)]) for dy in unique(days)]
        bv, bv_scarcity = battery_value(p, days, voll(d, o))
        cap = r.capacity_mw
        domestic = r.total_cost - r.trade_cost
        push!(rows, (case=case, weather_year=year, slope_multiplier=mult, scenario=name,
            nuclear_gw=(cap["nuclear_lto"] + cap["nuclear_new"]) / 1000,
            nuclear_lto_gw=cap["nuclear_lto"] / 1000, nuclear_new_gw=cap["nuclear_new"] / 1000,
            onshore_wind_gw=cap["onshore_wind"] / 1000, offshore_wind_gw=cap["offshore_wind"] / 1000,
            solar_pv_gw=cap["solar_pv"] / 1000, ccgt_gw=cap["ccgt"] / 1000, ocgt_gw=cap["ocgt"] / 1000,
            battery_gw=r.battery_mw / 1000, battery_gwh=r.battery_mwh / 1000,
            demand_twh=r.demand_mwh / 1e6,
            system_cost_bn_usd=r.total_cost / 1e9, domestic_cost_bn_usd=domestic / 1e9,
            net_trade_revenue_bn_usd=-r.trade_cost / 1e9,
            cost_usd_per_mwh_demand=r.total_cost / r.demand_mwh,
            exports_twh=r.exports_mwh / 1e6, imports_twh=r.imports_mwh / 1e6,
            gas_twh=(r.generation_mwh["ccgt"] + r.generation_mwh["ocgt"]) / 1e6,
            unserved_gwh=r.unserved_mwh / 1e3, curtailed_twh=r.curtail_mwh / 1e6, co2_mt=r.emissions_t / 1e6,
            price_mean=sum(p) / length(p), price_median=sort(p)[length(p) ÷ 2 + 1],
            hours_at_voll=count(>=(voll(d, o) - 1e-6), p), hours_below_1=count(<(1.0), p),
            mean_daily_spread=sum(spread) / length(spread),
            battery_value_usd_per_mw_yr=bv * 8760 / length(p),
            battery_value_scarcity_share=bv > 0 ? bv_scarcity / bv : 0.0, solve_s=t))
        prices[!, name] = p
        x = rows[end, :]
        @printf("%-13s %d x%g %-16s nuc %5.1f  on %5.1f  off %5.1f  PV %5.1f  gas %5.1f  bat %4.1f GW  %6.2f USD/MWh  exp %5.1f imp %5.1f TWh  battery %6.0f (%.0f s)\n",
                case, year, mult, name, x.nuclear_gw, x.onshore_wind_gw, x.offshore_wind_gw, x.solar_pv_gw, x.ccgt_gw + x.ocgt_gw,
                x.battery_gw, x.cost_usd_per_mwh_demand, x.exports_twh, x.imports_twh, x.battery_value_usd_per_mw_yr, t)
    end
    best = minimum(rows.system_cost_bn_usd)
    rows.within_1pct_of_min = rows.system_cost_bn_usd .<= 1.01 * best
    mkpath(joinpath(ROOT, "results", "capacity"))
    CSV.write(joinpath(ROOT, "results", "capacity", @sprintf("%s_%d_s%g.csv", case, year, mult)), rows)
    if case == "2035_trade" && year == 2024 && mult == 1.0
        CSV.write(joinpath(ROOT, "data", "processed", "capacity_prices_$(year).csv"), prices)
    end
end

main(parse(Int, ARGS[1]), ARGS[2], length(ARGS) >= 3 ? parse(Float64, ARGS[3]) : 1.0)
