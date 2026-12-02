# Phase 1 battery model in JuMP (same maths as src/bvf/battery.py, docs/model.md).

using JuMP
using HiGHS

"Technical and economic battery parameters (defaults as in the Python model)."
Base.@kwdef struct BatteryParams
    power_mw::Float64 = 1.0
    energy_mwh::Float64 = 2.0
    round_trip_efficiency::Float64 = 0.90
    soc_min_frac::Float64 = 0.0
    soc_max_frac::Float64 = 1.0
    soc_initial_frac::Float64 = 0.5
    soc_final_frac::Float64 = 0.5
    degradation_cost_eur_per_mwh::Float64 = 4.0
end

"Charge and discharge efficiency (each the square root of the round trip)."
eta(b::BatteryParams) = sqrt(b.round_trip_efficiency)

"""
    optimise_day(prices, dt, b; binary=true)

Maximise one day's arbitrage revenue minus degradation cost, with SOC fixed
at `soc_initial_frac` before the first period and at `soc_final_frac` after
the last. `binary=true` forbids simultaneous charge and discharge (MILP).
Returns a NamedTuple with the objective (EUR) and the schedule.
"""
function optimise_day(prices::AbstractVector{<:Real}, dt::Real, b::BatteryParams=BatteryParams();
                      binary::Bool=true)
    n = length(prices)
    m = Model(HiGHS.Optimizer)
    set_silent(m)
    set_attribute(m, "mip_rel_gap", 1e-7)  # same tolerance as the Python model

    @variable(m, 0 <= c[1:n] <= b.power_mw)  # charge, MW
    @variable(m, 0 <= p[1:n] <= b.power_mw)  # discharge, MW
    @variable(m, b.soc_min_frac * b.energy_mwh <= e[1:n] <= b.soc_max_frac * b.energy_mwh)  # SOC at end of t

    e0 = b.soc_initial_frac * b.energy_mwh
    @constraint(m, e[1] == e0 + (eta(b) * c[1] - p[1] / eta(b)) * dt)
    @constraint(m, [t = 2:n], e[t] == e[t-1] + (eta(b) * c[t] - p[t] / eta(b)) * dt)
    @constraint(m, e[n] == b.soc_final_frac * b.energy_mwh)

    if binary
        @variable(m, u[1:n], Bin)  # 1 = may charge, 0 = may discharge
        @constraint(m, [t = 1:n], c[t] <= b.power_mw * u[t])
        @constraint(m, [t = 1:n], p[t] <= b.power_mw * (1 - u[t]))
    end

    @objective(m, Max,
        sum(prices[t] * (p[t] - c[t]) * dt for t in 1:n) -
        b.degradation_cost_eur_per_mwh * sum((p[t] + c[t]) * dt for t in 1:n))

    optimize!(m)
    is_solved_and_feasible(m) || error("Solver did not reach optimality: $(termination_status(m))")
    return (objective=objective_value(m), charge=value.(c), discharge=value.(p), soc=value.(e))
end
