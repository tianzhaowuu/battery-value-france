import numpy as np
import pytest

from bvf.metrics import day_metrics, extreme_hit_rate, periods_to_fill, rank_correlation, shape_mae


def test_level_error_has_zero_shape_error():
    a = np.array([10.0, 50.0, 30.0, -5.0, 80.0, 20.0])
    m = day_metrics(a + 25.0, a, k=2)
    assert m["mae"] == pytest.approx(25.0)
    assert m["shape_mae"] == pytest.approx(0.0)
    assert m["rank_corr"] == pytest.approx(1.0)
    assert m["extreme_hit"] == 1.0


def test_reversed_shape():
    a = np.arange(8.0)
    assert rank_correlation(a[::-1], a) == pytest.approx(-1.0)
    assert extreme_hit_rate(a[::-1], a, k=2) == 0.0
    assert shape_mae(a[::-1], a) == pytest.approx(np.mean(np.abs(a[::-1] - a)))


def test_partial_hit():
    a = np.array([1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
    f = np.array([2.0, 1.0, 6.0, 4.0, 3.0, 5.0])  # cheapest {0,1} hit; dearest {2,5} vs {4,5}
    assert extreme_hit_rate(f, a, k=2) == pytest.approx(3 / 4)


def test_periods_to_fill():
    assert periods_to_fill(2.0, 1.0, 1.0) == 2
    assert periods_to_fill(2.0, 1.0, 0.25) == 8
    with pytest.raises(ValueError):
        extreme_hit_rate(np.arange(4.0), np.arange(4.0), k=3)
