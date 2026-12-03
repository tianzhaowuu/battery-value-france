# Cross-check of the phase 3 capacity model against NEA's Posy2.jl.
#
# The same French system (2035 demand, price-taker trade, pumped storage) is built twice:
# once with our own JuMP model (julia/src/capacity.jl) and once with Posy2's component
# builders. Both are solved with HiGHS and compared on total cost, capacities and prices.
#
# Usage (from the repository root; Posy2 needs Julia 1.11-1.12):
#     julia +1.12 --project=julia/posy julia/posy/cross_check.jl
# Writes results/posy_cross_check.csv.
#
# To compare like with like, both models use the switches in `Options` that match what
# Posy2 can express: a fixed 4 h battery, all storage losses on charging, lakes dispatched
# as observed, and 8,760 hours (29 February dropped: Posy2 requires a non-leap year).

# Our model lives in its own module: both JuMP and Nosy export `optimize!`.
module Own
include(joinpath(@__DIR__, "..", "src", "capacity.jl"))
end
using .Own: SystemData, Options, GENERATORS, PRICE_ZONES, row, fixed_cost, variable_cost, demand,
            load_system, subset, build_model, solve_and_report, voll
using Posy2, Nosy, HiGHS, CSV, DataFrames, Printf, Dates
import JuMP

const ROOT = normpath(joinpath(@__DIR__, "..", ".."))
const PS_POWER_MW = 5060.73
const DEMAND_TWH = 580.0
const UNSERVED_CAP_MW = 200_000.0
const LEVELS_GW = [nothing, 20.0, 40.0, 80.0]

"Build and solve the Posy2 version; return cost, capacities and hourly prices."
function solve_posy(d::SystemData, o::Options)
    H = length(d.demand)
    sim = Sim(JuMP.Model(HiGHS.Optimizer); mesh=TimeMesh())
    JuMP.set_silent(model(sim))
    s = Snapshot(sim, Dict(:posy => Posy2Options(tech_mode=:arguments, timeseries_mode=:arguments)))
    elec = Node("FR", EnergyCarrier("electricity FR", sim), rule=:curtailed, evalprice=true, tags=[:electricity])

    # Demand plus the fixed net export to Great Britain, as in build_model
    makedemand("Demand", "FR", elec, s; profile=demand(d, o) .+ (o.trade ? d.gb_net_export : zeros(H)))

    # Generators: annual fixed cost passed as fixed O&M (USD/kW-yr), so no annualisation differences
    rows = Dict(g => row(d, g) for g in GENERATORS)
    fom(g) = fixed_cost(rows[g]) / 1000
    vc(g) = variable_cost(rows[g], o.co2_price)
    lto_cap, new_cap = if o.nuclear_mw === nothing
        nothing, nothing
    else
        min(o.nuclear_mw, o.existing_nuclear_mw), max(0.0, o.nuclear_mw - o.existing_nuclear_mw)
    end
    makedispatchable("Nuclear LTO", elec, s; cap=lto_cap, maxcap=(lto_cap === nothing ? o.existing_nuclear_mw : nothing),
                     capacity_multiplier=d.nuclear_avail, om_fixed_cost=fom("nuclear_lto"), fuel_cost=vc("nuclear_lto"))
    makedispatchable("Nuclear new", elec, s; cap=new_cap, capacity_multiplier=d.nuclear_avail,
                     om_fixed_cost=fom("nuclear_new"), fuel_cost=vc("nuclear_new"))
    for (name, g, cf) in [("Onshore wind", "onshore_wind", d.cf_wind), ("Offshore wind", "offshore_wind", d.cf_offshore),
                          ("Solar PV", "solar_pv", d.cf_solar)]
        makeintermittentsource(name, elec, s; profile=cf, om_fixed_cost=fom(g), fuel_cost=vc(g))
    end
    makedispatchable("CCGT", elec, s; om_fixed_cost=fom("ccgt"), fuel_cost=vc("ccgt"))
    makedispatchable("OCGT", elec, s; om_fixed_cost=fom("ocgt"), fuel_cost=vc("ocgt"))
    makedispatchable("Unserved", elec, s; cap=UNSERVED_CAP_MW, fuel_cost=voll(d, o))

    # Existing hydro, dispatched as observed (curtailable at no cost)
    makeintermittentsource("Run of river", elec, s; cap=maximum(d.ror), profile=d.ror ./ maximum(d.ror))
    makeintermittentsource("Lakes", elec, s; cap=maximum(d.lake), profile=d.lake ./ maximum(d.lake))
    o.pumped_storage && makehydroreservoir("Pumped storage", "FR", elec, s; discharge_cap=d.ps_power, charge_cap=d.ps_power,
                       energy_cap=d.ps_energy, intake=0.0, roundtrip_eff=d.ps_eta)

    # Battery: fixed duration, whole 4 h system cost on power
    makebatterystorage("Battery", elec, s; duration=o.battery_duration_h, roundtrip_eff=0.85,
                       om_fixed_cost=fixed_cost(row(d, "battery_4h")) / 1000)

    # Price-taker links at observed neighbour prices and observed maximum schedules
    for (z, zone) in enumerate(PRICE_ZONES)
        o.trade || continue
        makepricelink(zone, elec, s; import_cap=d.import_cap[z], export_cap=d.export_cap[z],
                      spot_price=d.neighbour_price[:, z])
    end

    Nosy.optimize!(s, cost(s))
    JuMP.is_solved_and_feasible(model(sim)) || error("Posy2 model not solved")
    r = extract(s)
    cap(name) = capacity(r, "$name FR")
    (total_cost=JuMP.objective_value(model(sim)),
     capacity_mw=Dict("nuclear_lto" => cap("Nuclear LTO"), "nuclear_new" => cap("Nuclear new"),
                      "onshore_wind" => cap("Onshore wind"), "offshore_wind" => cap("Offshore wind"),
                      "solar_pv" => cap("Solar PV"), "ccgt" => cap("CCGT"), "ocgt" => cap("OCGT")),
     battery_mw=cap("Battery"), prices=collect(Float64, dualprice(elec)), cost_table=costs(r))
end

"""
Neighbour prices as Nosy applies them. Nosy treats a flow as a value at each time step, linear in
between, so with an hourly price the cost of the flow at step h is (p[h-1] + p[h]) / 2 (circular year).
Posy2 also rounds spot prices to cents. Our model, by default, treats the flow as constant over the hour.
"""
nosy_prices(d::SystemData) = SystemData(d.time_utc, d.demand, d.cf_wind, d.cf_solar, d.cf_offshore, d.nuclear_avail,
    d.ror, d.lake, d.month, (round.(d.neighbour_price; digits=2) .+ circshift(round.(d.neighbour_price; digits=2), (1, 0))) ./ 2,
    d.observed_net_export, d.export_cap, d.import_cap, d.gb_net_export, d.ps_power, d.ps_energy, d.ps_eta,
    d.usd_per_eur, d.costs)

function main()
    full = load_system(joinpath(ROOT, "data", "processed", "system_2024.csv"),
                       joinpath(ROOT, "data", "processed", "trade_2024.csv"),
                       joinpath(ROOT, "config", "costs_nea_cge2025.csv"); ps_power_mw=PS_POWER_MW)
    keep = findall(t -> !(month(t + Hour(1)) == 2 && day(t + Hour(1)) == 29), full.time_utc)  # Paris = UTC+1 in February
    d = subset(full, keep)
    length(d.demand) == 8760 || error("expected 8760 hours, got $(length(d.demand))")
    rows = DataFrame()
    for n in LEVELS_GW
        o = Options(nuclear_mw=(n === nothing ? nothing : 1000.0 * n), demand_twh=DEMAND_TWH * 8760 / length(full.demand),
                    battery_duration_h=4.0, charge_side_losses=true, lake_fixed=true)
        name = n === nothing ? "nuclear_free" : @sprintf("nuclear_%g_gw", n)
        runs = Pair{String,Any}[]
        t = @elapsed r = solve_and_report(build_model(d, o), d, o); push!(runs, "own_jump" => (r, t))
        dn = nosy_prices(d)
        t = @elapsed r = solve_and_report(build_model(dn, o), dn, o); push!(runs, "own_jump_nosy_trade_convention" => (r, t))
        t = @elapsed r = solve_posy(d, o); push!(runs, "posy2" => (r, t))
        posy = last(runs[end])[1]
        for (tool, (r, t)) in runs
            c = r.capacity_mw
            push!(rows, (scenario=name, tool=tool, system_cost_bn_usd=r.total_cost / 1e9,
                rel_diff_vs_posy2=(r.total_cost - posy.total_cost) / posy.total_cost,
                nuclear_lto_gw=c["nuclear_lto"] / 1000, nuclear_new_gw=c["nuclear_new"] / 1000,
                onshore_wind_gw=c["onshore_wind"] / 1000, offshore_wind_gw=c["offshore_wind"] / 1000,
                solar_pv_gw=c["solar_pv"] / 1000, ccgt_gw=c["ccgt"] / 1000, ocgt_gw=c["ocgt"] / 1000,
                battery_gw=r.battery_mw / 1000, price_mean=sum(r.prices) / length(r.prices),
                max_abs_price_diff_vs_posy2=maximum(abs.(r.prices .- posy.prices)),
                hours_at_voll=count(>=(voll(d, o) - 1e-6), r.prices), solve_s=t))
            @printf("%-14s %-32s cost %.5f bn USD  rel diff vs Posy2 %+.1e  on %.2f GW  CCGT %.2f GW  max |price diff| %.3g
",
                    name, tool, rows[end, :system_cost_bn_usd], rows[end, :rel_diff_vs_posy2], rows[end, :onshore_wind_gw],
                    rows[end, :ccgt_gw], rows[end, :max_abs_price_diff_vs_posy2])
        end
    end
    CSV.write(joinpath(ROOT, "results", "posy_cross_check.csv"), rows)
end

main()
