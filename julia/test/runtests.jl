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
