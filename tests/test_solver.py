"""Check that Pyomo can call HiGHS for both an LP and a MILP."""

import pyomo.environ as pyo
import pytest

SOLVER = "appsi_highs"


def test_lp_solves() -> None:
    m = pyo.ConcreteModel()
    m.x = pyo.Var(domain=pyo.NonNegativeReals)
    m.y = pyo.Var(domain=pyo.NonNegativeReals)
    m.obj = pyo.Objective(expr=3 * m.x + 2 * m.y, sense=pyo.maximize)
    m.c1 = pyo.Constraint(expr=m.x + m.y <= 4)
    m.c2 = pyo.Constraint(expr=m.x + 3 * m.y <= 6)
    pyo.SolverFactory(SOLVER).solve(m)
    assert pyo.value(m.obj) == pytest.approx(12.0)


def test_milp_differs_from_relaxation() -> None:
    # LP relaxation optimum is (3, 1.5) with objective 21;
    # the integer optimum is (4, 0) with objective 20.
    m = pyo.ConcreteModel()
    m.a = pyo.Var(domain=pyo.NonNegativeIntegers)
    m.b = pyo.Var(domain=pyo.NonNegativeIntegers)
    m.obj = pyo.Objective(expr=5 * m.a + 4 * m.b, sense=pyo.maximize)
    m.c1 = pyo.Constraint(expr=6 * m.a + 4 * m.b <= 24)
    m.c2 = pyo.Constraint(expr=m.a + 2 * m.b <= 6)
    pyo.SolverFactory(SOLVER).solve(m)
    assert pyo.value(m.obj) == pytest.approx(20.0)
    assert pyo.value(m.a) == pytest.approx(4.0)
