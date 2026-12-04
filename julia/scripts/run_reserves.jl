# Phase 3 v4: least-cost 2035 system with a reserve requirement (docs/model.md, v4).
#
# Usage (from the repository root, after the inputs of run_scenarios.jl):
#     julia --project=julia julia/scripts/run_reserves.jl <reserve GW> <thermal|storage_only> [nuclear GW]
# for example
#     julia --project=julia julia/scripts/run_reserves.jl 3 thermal
# 2035 demand with trade, 2024 weather, neighbour slope at the estimate. Nuclear is fixed at 61.37 GW unless
# a level or "free" is given. Writes results/reserves/R<GW>_<providers>_n<nuclear>.csv (one row).

using CSV, DataFrames, Printf
include(joinpath(@__DIR__, "..", "src", "capacity.jl"))

const ROOT = normpath(joinpath(@__DIR__, "..", ".."))
const YEAR = 2024
const PS_POWER_MW = 5060.73
const DEMAND_2035_TWH = 580.0

function main(reserve_gw::Float64, providers::String, nuclear::String)
    sys_csv = joinpath(ROOT, "data", "processed", "system_$(YEAR).csv")
    d = load_system(sys_csv, joinpath(ROOT, "data", "processed", "trade_$(YEAR).csv"),
                    joinpath(ROOT, "config", "costs_nea_cge2025.csv"); ps_power_mw=PS_POWER_MW)
    s = CSV.read(joinpath(ROOT, "results", "neighbour_price_slopes.csv"), DataFrame)
    slopes = [max(s[findfirst(==(z), s.zone), :slope_eur_per_mwh_per_gw], 0.0) for z in PRICE_ZONES] .*
             d.usd_per_eur ./ 1000
    share_n, share_g = providers == "thermal" ? (0.05, 0.10) : providers == "storage_only" ? (0.0, 0.0) :
                       error("providers must be thermal or storage_only")
    nuc = nuclear == "free" ? nothing : 1000 * parse(Float64, nuclear)
    o = Options(nuclear_mw=nuc, demand_twh=DEMAND_2035_TWH, trade=true, trade_slope=slopes,
                reserve_mw=1000 * reserve_gw, reserve_share_nuclear=share_n, reserve_share_gas=share_g)
    t = @elapsed r = solve_and_report(build_model(d, o), d, o)
    cap = r.capacity_mw
    H = length(r.prices)
    ru, rd = r.reserve_up_prices, r.reserve_down_prices
    by(dict, keys...) = sum(get(dict, k, 0.0) for k in keys) / 1000
    row = DataFrame(reserve_gw=reserve_gw, providers=providers, nuclear=nuclear,
        nuclear_gw=(cap["nuclear_lto"] + cap["nuclear_new"]) / 1000,
        onshore_wind_gw=cap["onshore_wind"] / 1000, offshore_wind_gw=cap["offshore_wind"] / 1000,
        solar_pv_gw=cap["solar_pv"] / 1000, ccgt_gw=cap["ccgt"] / 1000, ocgt_gw=cap["ocgt"] / 1000,
        battery_gw=r.battery_mw / 1000, battery_gwh=r.battery_mwh / 1000,
        cost_usd_per_mwh_demand=r.total_cost / r.demand_mwh, system_cost_bn_usd=r.total_cost / 1e9,
        co2_mt=r.emissions_t / 1e6, exports_twh=r.exports_mwh / 1e6, imports_twh=r.imports_mwh / 1e6,
        price_mean=sum(r.prices) / H,
        reserve_up_price_mean=sum(ru) / H, reserve_down_price_mean=sum(rd) / H,
        hours_reserve_up_priced=count(>(1e-3), ru), hours_reserve_down_priced=count(>(1e-3), rd),
        # Average reserve held, GW, by provider
        up_nuclear_gw=by(r.reserve_up_by, "nuclear_lto", "nuclear_new"), up_gas_gw=by(r.reserve_up_by, "ccgt", "ocgt"),
        up_battery_gw=by(r.reserve_up_by, "battery"), up_pumped_gw=by(r.reserve_up_by, "pumped"),
        up_lake_gw=by(r.reserve_up_by, "lake"),
        down_nuclear_gw=by(r.reserve_down_by, "nuclear_lto", "nuclear_new"), down_gas_gw=by(r.reserve_down_by, "ccgt", "ocgt"),
        down_battery_gw=by(r.reserve_down_by, "battery"), down_pumped_gw=by(r.reserve_down_by, "pumped"),
        down_lake_gw=by(r.reserve_down_by, "lake"), solve_s=t)
    dir = joinpath(ROOT, "results", "reserves")
    mkpath(dir)
    CSV.write(joinpath(dir, @sprintf("R%g_%s_n%s.csv", reserve_gw, providers, nuclear)), row)
    for (k, v) in pairs(row[1, :])
        println(k, " = ", v)
    end
end

main(parse(Float64, ARGS[1]), ARGS[2], length(ARGS) >= 3 ? ARGS[3] : "61.37")
