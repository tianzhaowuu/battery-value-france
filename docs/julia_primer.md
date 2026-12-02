# Julia for a Python / MATLAB user

A short guide to the Julia used in `julia/`, written while porting the phase 1 battery model from Pyomo to JuMP. Read it side by side with [`julia/src/battery.jl`](../julia/src/battery.jl) and [`src/bvf/battery.py`](../src/bvf/battery.py).

## Running code

| Task | Julia | Python equivalent |
|---|---|---|
| Project environment | `julia/Project.toml` + `Manifest.toml` | `environment.yml` / conda env |
| Run a script in the environment | `julia --project=julia julia/scripts/compare_battery.jl` | `python scripts/...` with `conda activate bvf` |
| Add a package | `julia --project=julia -e 'using Pkg; Pkg.add("JuMP")'` | `conda install ...` |
| Install exact versions from the manifest | `julia --project=julia -e 'using Pkg; Pkg.instantiate()'` | `conda env create -f environment.yml` |
| Run tests | `julia --project=julia julia/test/runtests.jl` | `pytest` |
| Load code from another file | `include("battery.jl")` | `import` |

The first run of a script is slow because Julia compiles functions the first time they are called ("time to first solve"). Later calls in the same session are fast. This is why a whole year of daily MILPs is run inside one Julia process, not one process per day.

## Syntax differences that matter here

| | Julia | Python (NumPy) | MATLAB |
|---|---|---|---|
| Indexing | 1-based, `x[1]`, `x[end]` | 0-based, `x[0]`, `x[-1]` | 1-based, `x(1)`, `x(end)` |
| Ranges | `1:n` (includes `n`) | `range(n)` (excludes `n`) | `1:n` |
| Element-wise ops | dot syntax: `a .* b`, `sqrt.(x)`, `x .<= 1` | `a * b` on arrays | `a .* b` |
| Matrix product | `A * B` | `A @ B` | `A * B` |
| Blocks | `function ... end`, `for ... end`, `if ... end` | indentation | `... end` |
| Strings | `"..."`, interpolation `"$(x)"` | f-strings | `sprintf` |
| Struct with defaults | `Base.@kwdef struct BatteryParams ... end` | `@dataclass` | class / struct |
| Named tuple return | `(objective=v, soc=e)` | `dict` / dataclass | struct |
| Unicode names | `≈`, `η` allowed | no | no |

Functions are chosen by the types of **all** arguments (multiple dispatch). `eta(b::BatteryParams)` is a method of `eta` for that type; another type could have its own `eta` method. This replaces most of what classes do in Python.

## JuMP vs Pyomo

| | JuMP | Pyomo |
|---|---|---|
| Model + solver | `m = Model(HiGHS.Optimizer)` | `m = pyo.ConcreteModel()`; solver chosen at solve time |
| Variables with bounds | `@variable(m, 0 <= c[1:n] <= P)` | `m.c = pyo.Var(m.T, bounds=(0, P))` |
| Binary | `@variable(m, u[1:n], Bin)` | `pyo.Var(m.T, domain=pyo.Binary)` |
| Indexed constraints | `@constraint(m, [t = 2:n], e[t] == e[t-1] + ...)` | `pyo.Constraint(m.T, rule=...)` |
| Objective | `@objective(m, Max, sum(... for t in 1:n))` | `pyo.Objective(expr=..., sense=pyo.maximize)` |
| Solve and check | `optimize!(m)`; `is_solved_and_feasible(m)` | `opt.solve(m)`; check termination condition |
| Values | `value.(c)`, `objective_value(m)` | `pyo.value(m.c[t])` |
| Dual (shadow price) | `dual(con)` (LP only) | `m.dual` suffix |

The macros (`@variable`, `@constraint`) read the algebra directly, so the code looks like the maths in `docs/model.md`. Duals will matter in the capacity-expansion model: the dual of the hourly demand-balance constraint is the electricity price.

## Check

`julia/scripts/compare_battery.jl` solves every day's perfect-foresight MILP in JuMP and compares the objective with the Pyomo results in `results/backtest_daily.csv`. Result: [`results/julia_vs_python_battery.csv`](../results/julia_vs_python_battery.csv).
