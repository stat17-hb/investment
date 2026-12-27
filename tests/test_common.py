import pandas as pd
import pytest

from common.metrics import annual_volatility, cagr, max_drawdown, xirr
from common.prices import load_close, load_closes, save_close


def test_cagr_doubles_in_one_year():
    idx = pd.to_datetime(["2021-01-01", "2022-01-01"])
    assert cagr(pd.Series([100.0, 200.0], index=idx)) == pytest.approx(100.0, rel=2e-3)


def test_cagr_matches_xirr_for_single_deposit():
    idx = pd.date_range("2015-01-01", "2020-01-01", freq="YS")
    values = pd.Series([100.0, 110, 90, 130, 150, 160], index=idx)
    irr = xirr([(idx[0], -100.0), (idx[-1], 160.0)])
    assert cagr(values) == pytest.approx(irr, rel=1e-6)


def test_max_drawdown():
    assert max_drawdown(pd.Series([100.0, 120, 60, 90, 130])) == pytest.approx(-50.0)
    assert max_drawdown(pd.Series(dtype=float)) == 0.0


def test_annual_volatility_zero_for_flat_returns():
    assert annual_volatility(pd.Series([0.01] * 10)) == pytest.approx(0.0)


def test_save_and_load_close_roundtrip(tmp_path):
    idx = pd.date_range("2024-01-01", periods=5, freq="D")
    save_close(pd.Series([1.0, 2, 3, 4, 5], index=idx), tmp_path / "AAA.csv")
    save_close(pd.Series([5.0, 4, 3, 2], index=idx[1:]), tmp_path / "BBB.csv")
    s = load_close(tmp_path / "AAA.csv")
    assert list(s) == [1.0, 2, 3, 4, 5]
    df = load_closes(tmp_path, ["AAA", "BBB"], start="2024-01-02", end="2024-01-04")
    assert list(df.index.day) == [2, 3, 4]
