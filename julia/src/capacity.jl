# Single-zone capacity expansion with hourly dispatch (docs/model.md, phase 3).

using JuMP
using HiGHS
using CSV
using DataFrames
using Dates

const HOURS_PER_YEAR = 8760.0
const REPORT_CARBON_PRICE = 50.0  # USD/tCO2 used in the NEA/EPRI tables
const VOLL = 4000.0               # cost of unserved energy per MWh (SDAC reference max price)

"Inputs of one model run (hourly series and cost table)."
struct SystemData
    time_utc::Vector{DateTime}
    demand::Vector{Float64}       # MW
    cf_wind::Vector{Float64}
    cf_solar::Vector{Float64}
    nuclear_avail::Vector{Float64}
    ror::Vector{Float64}          # MW, fixed run-of-river output
    lake::Vector{Float64}         # MW, observed lake output (gives monthly budgets)
    month::Vector{Int}
    costs::DataFrame              # rows of config/costs_nea_cge2025.csv
end

function load_system(system_csv::AbstractString, costs_csv::AbstractString)
    s = CSV.read(system_csv, DataFrame)
    t = DateTime.(replace.(String.(s.time_utc), "Z" => ""))
    SystemData(t, s.demand_mw, s.cf_wind, s.cf_solar, s.nuclear_avail, s.ror_mw, s.lake_mw, s.month,
               CSV.read(costs_csv, DataFrame))
end

"Cost row of a technology."
row(d::SystemData, tech::AbstractString) = d.costs[findfirst(==(tech), d.costs.tech), :]

"Annualised fixed cost (USD per MW-year): levelised investment + decommissioning + fixed O&M."
fixed_cost(r) = (r.investment_usd_per_mwh + r.decom_usd_per_mwh + r.fom_usd_per_mwh) *
                r.report_capacity_factor * HOURS_PER_YEAR

"Emission factor (tCO2/MWh) implied by the report's carbon cost at USD 50/t."
emission_factor(r) = r.carbon_usd_per_mwh_at_50 / REPORT_CARBON_PRICE

"Variable cost (USD/MWh) at a carbon price (USD/t)."
variable_cost(r, co2_price) = r.fuel_usd_per_mwh + r.vom_usd_per_mwh + co2_price * emission_factor(r)

const GENERATORS = ["nuclear_lto", "nuclear_new", "onshore_wind", "solar_pv", "ccgt", "ocgt"]

"""
    build_model(d; nuclear_mw=nothing, existing_nuclear_mw, co2_price=50.0, co2_cap_t=nothing)

Least-cost capacities and hourly dispatch. `nuclear_mw` fixes total nuclear
capacity (LTO first, up to `existing_nuclear_mw`); `nothing` leaves it free.
"""
function build_model(d::SystemData; nuclear_mw=nothing, existing_nuclear_mw::Real,
                     co2_price::Real=REPORT_CARBON_PRICE, co2_cap_t=nothing)
    H = length(d.demand)
    m = Model(HiGHS.Optimizer)
    set_silent(m)

    avail = Dict("nuclear_lto" => d.nuclear_avail, "nuclear_new" => d.nuclear_avail,
                 "onshore_wind" => d.cf_wind, "solar_pv" => d.cf_solar,
                 "ccgt" => ones(H), "ocgt" => ones(H))
    rows = Dict(g => row(d, g) for g in GENERATORS)
    bat = row(d, "battery_4h")
    eta = sqrt(0.85)  # report: 85% round trip
    duration = 4.0    # v1: fixed 4 h battery (cost given per kW of a 4 h system)

    @variable(m, K[g in GENERATORS] >= 0)          # MW
    @variable(m, x[g in GENERATORS, h in 1:H] >= 0)  # MWh in hour h
    @variable(m, Kb >= 0)                          # battery power, MW
    @variable(m, qc[1:H] >= 0)
    @variable(m, qd[1:H] >= 0)
    @variable(m, soc[1:H] >= 0)
    @variable(m, lake[1:H] >= 0)
    @variable(m, unserved[1:H] >= 0)
    @variable(m, curtail[1:H] >= 0)

    @constraint(m, K["nuclear_lto"] <= existing_nuclear_mw)
    if nuclear_mw !== nothing
        @constraint(m, K["nuclear_lto"] + K["nuclear_new"] == nuclear_mw)
    end
    @constraint(m, [g in GENERATORS, h in 1:H], x[g, h] <= avail[g][h] * K[g])

    # Lakes: existing capacity, monthly energy as observed
    @constraint(m, [h in 1:H], lake[h] <= maximum(d.lake))
    for mo in unique(d.month)
        idx = findall(==(mo), d.month)
        @constraint(m, sum(lake[h] for h in idx) == sum(d.lake[idx]))
    end

    # Battery (cyclic over the year)
    @constraint(m, [h in 1:H], qc[h] <= Kb)
    @constraint(m, [h in 1:H], qd[h] <= Kb)
    @constraint(m, [h in 1:H], soc[h] <= duration * Kb)
    @constraint(m, [h in 1:H], soc[h] == (h == 1 ? soc[H] : soc[h-1]) + eta * qc[h] - qd[h] / eta)

    @constraint(m, balance[h in 1:H],
        sum(x[g, h] for g in GENERATORS) + d.ror[h] + lake[h] + qd[h] - qc[h] + unserved[h] - curtail[h] == d.demand[h])

    @expression(m, emissions, sum(emission_factor(rows[g]) * x[g, h] for g in GENERATORS, h in 1:H))
    if co2_cap_t !== nothing
        @constraint(m, co2cap, m[:emissions] <= co2_cap_t)
    end

    @objective(m, Min,
        sum(fixed_cost(rows[g]) * K[g] for g in GENERATORS) + fixed_cost(bat) * Kb +
        sum(variable_cost(rows[g], co2_price) * x[g, h] for g in GENERATORS, h in 1:H) +
        VOLL * sum(unserved))
    return m
end

"Solve and collect results; prices are the duals of the hourly balance (USD/MWh)."
function solve_and_report(m::Model, d::SystemData)
    optimize!(m)
    is_solved_and_feasible(m) || error("Not solved: $(termination_status(m))")
    K = m[:K]; x = m[:x]
    H = length(d.demand)
    gen = Dict(g => sum(value(x[g, h]) for h in 1:H) for g in GENERATORS)
    # For a minimisation, the dual of the balance equality is d(total cost)/d(demand_h):
    # the marginal cost of one more MWh in hour h, i.e. the price.
    prices = [dual(m[:balance][h]) for h in 1:H]
    (capacity_mw=Dict(g => value(K[g]) for g in GENERATORS), battery_mw=value(m[:Kb]),
     generation_mwh=gen, lake_mwh=sum(value.(m[:lake])), ror_mwh=sum(d.ror),
     unserved_mwh=sum(value.(m[:unserved])), curtail_mwh=sum(value.(m[:curtail])),
     battery_discharge_mwh=sum(value.(m[:qd])),
     total_cost=objective_value(m), emissions_t=sum(emission_factor(row(d, g)) * gen[g] for g in GENERATORS),
     prices=prices)
end
