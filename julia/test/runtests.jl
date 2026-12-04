using Test
include(joinpath(@__DIR__, "..", "src", "battery.jl"))

@testset "battery model" begin
    b = BatteryParams()
    prices = [10.0, -20.0, 5.0, 80.0, 120.0, 30.0, -5.0, 90.0]
    for dt in (1.0, 0.25)
        r = optimise_day(prices, dt, b)
        # SOC stays within bounds and ends at 50%
        @test all(-1e-7 .<= r.soc .<= b.energy_mwh + 1e-7)
        @test r.soc[end] ≈ 0.5 * b.energy_mwh atol = 1e-7
        # Energy conservation: SOC change = eta_c * charged - discharged / eta_d
        @test r.soc[end] - 0.5 * b.energy_mwh ≈
              (eta(b) * sum(r.charge) - sum(r.discharge) / eta(b)) * dt atol = 1e-6
        # MILP: never charge and discharge in the same period
        @test all(min.(r.charge, r.discharge) .<= 1e-7)
    end
    # Flat prices: nothing to earn after degradation cost
    @test optimise_day(fill(50.0, 24), 1.0, b).objective ≈ 0 atol = 1e-6
end

include(joinpath(@__DIR__, "..", "src", "capacity.jl"))

"A small synthetic system (48 hours, no trade) with the real cost table."
function toy_system(; ps_power=0.0)
    H = 48
    t = [DateTime(2024, 1, 1) + Hour(h - 1) for h in 1:H]
    demand = [50_000.0 + 10_000.0 * sin(2pi * h / 24) for h in 1:H]
    wind = [0.3 + 0.2 * cos(2pi * h / 24) for h in 1:H]
    solar = [max(0.0, sin(pi * (mod(h - 1, 24) - 6) / 12)) for h in 1:H]
    costs = CSV.read(joinpath(@__DIR__, "..", "..", "config", "costs_nea_cge2025.csv"), DataFrame)
    Z = length(PRICE_ZONES)
    SystemData(t, demand, wind, solar, wind, fill(0.9, H), fill(5_000.0, H), fill(2_000.0, H), ones(Int, H),
               zeros(H, Z), zeros(H, Z), zeros(Z), zeros(Z), zeros(H), ps_power, 4 * ps_power, 0.8, 1.08, costs)
end

@testset "capacity model reserves" begin
    d = toy_system()
    base = Options(trade=false, nuclear_mw=40_000.0)
    r0 = solve_and_report(build_model(d, base), d, base)
    # A zero requirement leaves the model unchanged
    z = Options(trade=false, nuclear_mw=40_000.0, reserve_mw=0.0)
    @test solve_and_report(build_model(d, z), d, z).total_cost ≈ r0.total_cost rtol = 1e-9
    # A requirement can only raise cost; holdings meet it in every hour
    for share in (0.05, 0.0)
        o = Options(trade=false, nuclear_mw=40_000.0, reserve_mw=3_000.0,
                    reserve_share_nuclear=share, reserve_share_gas=2share)
        m = build_model(d, o)
        r = solve_and_report(m, d, o)
        @test r.total_cost >= r0.total_cost - 1e-6
        @test all(sum(value.(m[:ru][:, h])) >= 3_000.0 - 1e-6 for h in 1:48)
        @test all(sum(value.(m[:rd][:, h])) >= 3_000.0 - 1e-6 for h in 1:48)
        @test all(r.reserve_up_prices .>= -1e-6)
        if share == 0.0
            # Only storage and lakes can hold reserve: with 2 GW of lakes, batteries must be built
            @test r.battery_mw >= 1_000.0 - 1e-3
        end
    end
end
