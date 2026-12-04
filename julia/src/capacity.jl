# Single-zone capacity expansion with hourly dispatch (docs/model.md, phase 3, v2 and v3 additions).

using JuMP
using HiGHS
using CSV
using DataFrames
using Dates

const HOURS_PER_YEAR = 8760.0
const REPORT_CARBON_PRICE = 50.0  # USD/tCO2 used in the NEA/EPRI tables
const VOLL_EUR = 4000.0           # cost of unserved energy, EUR/MWh (SDAC reference max price)
const PRICE_ZONES = ["BE", "DE_LU", "CH", "IT_NORD", "ES"]
const PS_POWER_MW = 5060.73       # pumped storage installed capacity reported to ENTSO-E for FR (2024)
const DEMAND_2035_TWH = 580.0     # RTE Bilan previsionnel 2025, "decarbonation rapide"
# NREL (Cole et al. 2025, p. 14): 4 h system = 241 $/kWh energy + 372 $/kW power
const BATTERY_POWER_SHARE = 372.0 / (4 * 241.0 + 372.0)

"Inputs of one model run."
struct SystemData
    time_utc::Vector{DateTime}
    demand::Vector{Float64}       # MW (2024 profile)
    cf_wind::Vector{Float64}
    cf_solar::Vector{Float64}
    cf_offshore::Vector{Float64}
    nuclear_avail::Vector{Float64}
    ror::Vector{Float64}          # MW, run-of-river
    lake::Vector{Float64}         # MW, observed lake output (monthly budgets)
    month::Vector{Int}
    neighbour_price::Matrix{Float64}  # H x zones, USD/MWh
    observed_net_export::Matrix{Float64}  # H x zones, MW (France -> neighbour, scheduled)
    export_cap::Vector{Float64}       # MW per zone
    import_cap::Vector{Float64}
    gb_net_export::Vector{Float64}    # MW, fixed
    ps_power::Float64                 # MW, pumped storage
    ps_energy::Float64                # MWh
    ps_eta::Float64                   # round trip
    usd_per_eur::Float64              # ECB annual average of the weather year
    costs::DataFrame
end

"Smallest reservoir (MWh) that could have run an observed pump/turbine schedule with round trip `eta`."
function implied_storage(pump::Vector{Float64}, turbine::Vector{Float64}, eta::Float64)
    level = cumsum(sqrt(eta) .* pump .- turbine ./ sqrt(eta))
    return maximum(level) - min(0.0, minimum(level))
end

function load_system(system_csv, trade_csv, costs_csv; ps_power_mw::Real)
    s = CSV.read(system_csv, DataFrame)
    tr = CSV.read(trade_csv, DataFrame)
    nrow(s) == nrow(tr) && s.time_utc == tr.time_utc || error("system and trade files are not aligned")
    t = DateTime.(replace.(String.(s.time_utc), "Z" => ""))
    fx = only(unique(tr.usd_per_eur))
    prices = fx .* hcat([tr[!, "price_$z"] for z in PRICE_ZONES]...)   # EUR -> USD
    net = hcat([tr[!, "exp_$z"] .- tr[!, "imp_$z"] for z in PRICE_ZONES]...)
    eta = sum(tr.ps_turbine_mw) / sum(tr.ps_pump_mw)
    SystemData(t, s.demand_mw, s.cf_wind, s.cf_solar, tr.cf_offshore, s.nuclear_avail, s.ror_mw, s.lake_mw, s.month,
               prices, net, [maximum(tr[!, "exp_$z"]) for z in PRICE_ZONES], [maximum(tr[!, "imp_$z"]) for z in PRICE_ZONES],
               tr.exp_GB .- tr.imp_GB, ps_power_mw, implied_storage(tr.ps_pump_mw, tr.ps_turbine_mw, eta), eta, fx,
               CSV.read(costs_csv, DataFrame))
end

row(d::SystemData, tech::AbstractString) = d.costs[findfirst(==(tech), d.costs.tech), :]

"Annualised fixed cost (USD per MW-year): levelised investment + decommissioning + fixed O&M."
fixed_cost(r) = (r.investment_usd_per_mwh + r.decom_usd_per_mwh + r.fom_usd_per_mwh) *
                r.report_capacity_factor * HOURS_PER_YEAR

"Emission factor (tCO2/MWh) implied by the report's carbon cost at USD 50/t."
emission_factor(r) = r.carbon_usd_per_mwh_at_50 / REPORT_CARBON_PRICE

"Variable cost (USD/MWh) at a carbon price (USD/t)."
variable_cost(r, co2_price) = r.fuel_usd_per_mwh + r.vom_usd_per_mwh + co2_price * emission_factor(r)

const GENERATORS = ["nuclear_lto", "nuclear_new", "onshore_wind", "offshore_wind", "solar_pv", "ccgt", "ocgt"]

Base.@kwdef struct Options
    nuclear_mw::Union{Nothing,Float64} = nothing  # total nuclear fixed, or free
    existing_nuclear_mw::Float64 = 61370.0         # LTO ceiling
    demand_twh::Union{Nothing,Float64} = nothing   # rescale demand, or keep the 2024 level
    trade::Bool = true
    pumped_storage::Bool = true
    co2_price::Float64 = REPORT_CARBON_PRICE
    voll_eur::Float64 = VOLL_EUR
    # Neighbour price response (docs/model.md, v3): USD/MWh per MW of French net export, one per zone
    trade_slope::Vector{Float64} = zeros(length(PRICE_ZONES))
    trade_tranches::Int = 4
    # Switches used by the Posy2.jl cross-check (julia/posy/cross_check.jl):
    battery_duration_h::Union{Nothing,Float64} = nothing  # fix energy = duration x power, or free
    charge_side_losses::Bool = false   # all storage losses on charging (Posy2) instead of sqrt split
    lake_fixed::Bool = false           # dispatch lakes as observed instead of within monthly budgets
    # Reserve requirement (docs/model.md, v4): MW up and down in every hour; 0 = none
    reserve_mw::Float64 = 0.0
    reserve_hold_h::Float64 = 1.0      # hours of full activation storage must be able to sustain
    reserve_share_nuclear::Float64 = 0.05  # spinning reserve as a share of current output
    reserve_share_gas::Float64 = 0.10
end

"Keep only hours `idx` (e.g. drop 29 February so that a tool with a 8,760-hour year can read the data)."
subset(d::SystemData, idx) = SystemData(d.time_utc[idx], d.demand[idx], d.cf_wind[idx], d.cf_solar[idx],
    d.cf_offshore[idx], d.nuclear_avail[idx], d.ror[idx], d.lake[idx], d.month[idx], d.neighbour_price[idx, :],
    d.observed_net_export[idx, :], d.export_cap, d.import_cap, d.gb_net_export[idx], d.ps_power, d.ps_energy,
    d.ps_eta, d.usd_per_eur, d.costs)

"""Neighbour price slopes (USD/MWh per MW, in PRICE_ZONES order) from `slopes_csv`
(results/neighbour_price_slopes.csv, EUR/MWh per GW), times `multiplier`; negative estimates count as zero."""
function neighbour_slopes(d::SystemData, slopes_csv::AbstractString, multiplier::Float64=1.0)
    multiplier == 0 && return zeros(length(PRICE_ZONES))
    s = CSV.read(slopes_csv, DataFrame)
    eur_per_gw = [s[findfirst(==(z), s.zone), :slope_eur_per_mwh_per_gw] for z in PRICE_ZONES]
    return multiplier .* max.(eur_per_gw, 0.0) .* d.usd_per_eur ./ 1000
end

"Cost of unserved energy in USD/MWh."
voll(d::SystemData, o::Options) = o.voll_eur * d.usd_per_eur

"Charging and discharging efficiencies for a round trip `rte`."
efficiencies(rte, o::Options) = o.charge_side_losses ? (rte, 1.0) : (sqrt(rte), sqrt(rte))

demand(d::SystemData, o::Options) =
    o.demand_twh === nothing ? d.demand : d.demand .* (1e6 * o.demand_twh / sum(d.demand))

function build_model(d::SystemData, o::Options)
    H = length(d.demand)
    Z = length(PRICE_ZONES)
    D = demand(d, o)
    m = Model(HiGHS.Optimizer)
    set_silent(m)

    avail = Dict("nuclear_lto" => d.nuclear_avail, "nuclear_new" => d.nuclear_avail,
                 "onshore_wind" => d.cf_wind, "offshore_wind" => d.cf_offshore, "solar_pv" => d.cf_solar,
                 "ccgt" => ones(H), "ocgt" => ones(H))
    rows = Dict(g => row(d, g) for g in GENERATORS)
    bat = fixed_cost(row(d, "battery_4h"))
    cP = BATTERY_POWER_SHARE * bat                # per MW
    cE = (1 - BATTERY_POWER_SHARE) * bat / 4      # per MWh
    eta_c, eta_d = efficiencies(0.85, o)

    @variable(m, K[g in GENERATORS] >= 0)
    @variable(m, x[g in GENERATORS, h in 1:H] >= 0)
    @variable(m, KP >= 0)            # battery power, MW
    @variable(m, KE >= 0)            # battery energy, MWh
    @variable(m, qc[1:H] >= 0)
    @variable(m, qd[1:H] >= 0)
    @variable(m, soc[1:H] >= 0)
    @variable(m, lake[1:H] >= 0)
    @variable(m, unserved[1:H] >= 0)
    @variable(m, 0 <= curtail[h in 1:H] <= d.ror[h])
    # Trade: net export n = observed + sum(up tranches) - sum(down tranches), see docs/model.md (v3)
    Kt = o.trade_tranches
    nobs = d.observed_net_export
    up_w = [(d.export_cap[z] - nobs[h, z]) / Kt for z in 1:Z, h in 1:H]
    dn_w = [(nobs[h, z] + d.import_cap[z]) / Kt for z in 1:Z, h in 1:H]
    @variable(m, 0 <= tu[z in 1:Z, h in 1:H, k in 1:Kt] <= (o.trade ? up_w[z, h] : 0.0))
    @variable(m, 0 <= td[z in 1:Z, h in 1:H, k in 1:Kt] <= (o.trade ? dn_w[z, h] : 0.0))
    n0 = o.trade ? nobs : zeros(H, Z)
    @expression(m, net_export[z in 1:Z, h in 1:H], n0[h, z] + sum(tu[z, h, k] - td[z, h, k] for k in 1:Kt))
    ps = o.pumped_storage
    @variable(m, 0 <= ps_pump[1:H] <= (ps ? d.ps_power : 0.0))
    @variable(m, 0 <= ps_turb[1:H] <= (ps ? d.ps_power : 0.0))
    @variable(m, 0 <= ps_level[1:H] <= (ps ? d.ps_energy : 0.0))

    @constraint(m, K["nuclear_lto"] <= o.existing_nuclear_mw)
    if o.nuclear_mw !== nothing
        @constraint(m, K["nuclear_lto"] + K["nuclear_new"] == o.nuclear_mw)
    end
    @constraint(m, [g in GENERATORS, h in 1:H], x[g, h] <= avail[g][h] * K[g])

    @constraint(m, [h in 1:H], lake[h] <= maximum(d.lake))
    o.lake_fixed && @constraint(m, [h in 1:H], lake[h] == d.lake[h])
    for mo in unique(d.month)
        idx = findall(==(mo), d.month)
        @constraint(m, sum(lake[h] for h in idx) == sum(d.lake[idx]))
    end

    @constraint(m, [h in 1:H], qc[h] <= KP)
    @constraint(m, [h in 1:H], qd[h] <= KP)
    @constraint(m, [h in 1:H], soc[h] <= KE)
    @constraint(m, [h in 1:H], soc[h] == (h == 1 ? soc[H] : soc[h-1]) + eta_c * qc[h] - qd[h] / eta_d)
    o.battery_duration_h === nothing || @constraint(m, KE == o.battery_duration_h * KP)

    ps_c, ps_d = efficiencies(d.ps_eta, o)
    @constraint(m, [h in 1:H], ps_level[h] == (h == 1 ? ps_level[H] : ps_level[h-1]) + ps_c * ps_pump[h] - ps_turb[h] / ps_d)

    o.reserve_mw > 0 && add_reserves!(m, d, o, eta_c, eta_d, ps_c, ps_d)

    gb = o.trade ? d.gb_net_export : zeros(H)
    @constraint(m, balance[h in 1:H],
        sum(x[g, h] for g in GENERATORS) + d.ror[h] + lake[h] + qd[h] - qc[h] + ps_turb[h] - ps_pump[h] +
        unserved[h] - curtail[h] == D[h] + gb[h] + sum(net_export[z, h] for z in 1:Z))

    @expression(m, emissions, sum(emission_factor(rows[g]) * x[g, h] for g in GENERATORS, h in 1:H))
    p, sl = d.neighbour_price, o.trade_slope
    @expression(m, trade_cost, sum(-p[h, z] * n0[h, z] +
        sum(-(p[h, z] - sl[z] * (k - 0.5) * up_w[z, h]) * tu[z, h, k] +
             (p[h, z] + sl[z] * (k - 0.5) * dn_w[z, h]) * td[z, h, k] for k in 1:Kt) for z in 1:Z, h in 1:H))

    @objective(m, Min,
        sum(fixed_cost(rows[g]) * K[g] for g in GENERATORS) + cP * KP + cE * KE +
        sum(variable_cost(rows[g], o.co2_price) * x[g, h] for g in GENERATORS, h in 1:H) +
        trade_cost + voll(d, o) * sum(unserved))
    return m
end

const THERMAL = ["nuclear_lto", "nuclear_new", "ccgt", "ocgt"]

"Upward and downward reserve requirement and who can provide it (docs/model.md, v4)."
function add_reserves!(m::Model, d::SystemData, o::Options, eta_c, eta_d, ps_c, ps_d)
    H = length(d.demand)
    Hr = o.reserve_hold_h
    x, K, KP, KE = m[:x], m[:K], m[:KP], m[:KE]
    qc, qd, soc = m[:qc], m[:qd], m[:soc]
    pp, pt, pl = m[:ps_pump], m[:ps_turb], m[:ps_level]
    lake = m[:lake]
    share = Dict("nuclear_lto" => o.reserve_share_nuclear, "nuclear_new" => o.reserve_share_nuclear,
                 "ccgt" => o.reserve_share_gas, "ocgt" => o.reserve_share_gas)
    avail = Dict("nuclear_lto" => d.nuclear_avail, "nuclear_new" => d.nuclear_avail, "ccgt" => ones(H), "ocgt" => ones(H))
    prev(v, h) = h == 1 ? v[H] : v[h-1]
    @variable(m, ru[i in [THERMAL; "battery"; "pumped"; "lake"], 1:H] >= 0)
    @variable(m, rd[i in [THERMAL; "battery"; "pumped"; "lake"], 1:H] >= 0)
    for g in THERMAL
        @constraint(m, [h in 1:H], ru[g, h] <= share[g] * x[g, h])
        @constraint(m, [h in 1:H], rd[g, h] <= share[g] * x[g, h])
        @constraint(m, [h in 1:H], x[g, h] + ru[g, h] <= avail[g][h] * K[g])
    end
    for (i, c, dch, lev, P, E, ec, ed) in (("battery", qc, qd, soc, KP, KE, eta_c, eta_d),
                                           ("pumped", pp, pt, pl, d.ps_power, d.ps_energy, ps_c, ps_d))
        @constraint(m, [h in 1:H], dch[h] - c[h] + ru[i, h] <= P)
        @constraint(m, [h in 1:H], c[h] - dch[h] + rd[i, h] <= P)
        for e in (h -> lev[h], h -> prev(lev, h))
            @constraint(m, [h in 1:H], e(h) - ru[i, h] * Hr / ed >= 0)
            @constraint(m, [h in 1:H], e(h) + rd[i, h] * Hr * ec <= E)
        end
    end
    @constraint(m, [h in 1:H], lake[h] + ru["lake", h] <= maximum(d.lake))
    @constraint(m, [h in 1:H], rd["lake", h] <= lake[h])
    @constraint(m, reserve_up[h in 1:H], sum(ru[:, h]) >= o.reserve_mw)
    @constraint(m, reserve_down[h in 1:H], sum(rd[:, h]) >= o.reserve_mw)
    return m
end

"Solve and collect results; prices are the duals of the hourly balance (USD/MWh)."
function solve_and_report(m::Model, d::SystemData, o::Options)
    optimize!(m)
    is_solved_and_feasible(m) || error("Not solved: $(termination_status(m))")
    H = length(d.demand)
    x = m[:x]
    gen = Dict(g => sum(value(x[g, h]) for h in 1:H) for g in GENERATORS)
    # For a minimisation, the dual of the balance equality is d(total cost)/d(demand_h): the price.
    prices = [dual(m[:balance][h]) for h in 1:H]
    n = value.(m[:net_export])
    exports = sum(max.(n, 0.0)); imports = sum(max.(-n, 0.0))
    (capacity_mw=Dict(g => value(m[:K][g]) for g in GENERATORS),
     battery_mw=value(m[:KP]), battery_mwh=value(m[:KE]),
     generation_mwh=gen, unserved_mwh=sum(value.(m[:unserved])), curtail_mwh=sum(value.(m[:curtail])),
     exports_mwh=exports, imports_mwh=imports, trade_cost=value(m[:trade_cost]),
     total_cost=objective_value(m), demand_mwh=sum(demand(d, o)),
     emissions_t=sum(emission_factor(row(d, g)) * gen[g] for g in GENERATORS),
     prices=prices,
     reserve_up_prices=haskey(m, :reserve_up) ? [dual(m[:reserve_up][h]) for h in 1:H] : zeros(H),
     reserve_down_prices=haskey(m, :reserve_down) ? [dual(m[:reserve_down][h]) for h in 1:H] : zeros(H),
     reserve_up_by=haskey(m, :ru) ? Dict(i => sum(value.(m[:ru][i, :])) / H for i in axes(m[:ru], 1)) : Dict{String,Float64}(),
     reserve_down_by=haskey(m, :rd) ? Dict(i => sum(value.(m[:rd][i, :])) / H for i in axes(m[:rd], 1)) : Dict{String,Float64}())
end
