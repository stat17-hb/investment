"""월 납입금이 있을 때 성과 지표와 Buy & Hold 비교가 맞게 계산되는지 검증"""
import numpy as np
import pandas as pd
import pytest

from strategies.stddev.backtest import Backtester, _xirr


def make_data(prices, index, signal=0):
    return pd.DataFrame({'Close': prices, 'Signal': signal, 'MA_20': prices}, index=index)


def growth_data(years=3, annual=0.10):
    """달력 기준으로 정확히 연 annual씩 오르는 가격 (매일 같은 비율)"""
    index = pd.bdate_range('2020-01-01', '2020-01-01' if years == 0 else f'{2020 + years}-01-01')
    t = (index - index[0]).days / 365.25
    return make_data(100 * (1 + annual) ** t, index)


def test_buy_hold_invests_initial_capital_and_every_contribution():
    """1, 2번: 시작 자본을 현금으로 두지 않고, 분할 매수 기간이 끝나도 납입금을 계속 투자한다"""
    data = growth_data(years=3)
    bt = Backtester(data=data, initial_capital=10_000, position_size=1_000,
                    monthly_contribution=1_000, buy_hold_splits=12)
    r = bt.run()
    months = data.index.to_period('M').nunique()
    assert r['buy_hold_total_contributed'] == pytest.approx(10_000 + 1_000 * months)
    assert r['buy_hold_total_invested'] == pytest.approx(r['buy_hold_total_contributed'])
    assert r['buy_hold_buy_count'] == months  # 12개월에서 멈추지 않음


def test_cagr_is_money_weighted_irr():
    """3번: 모든 돈이 연 10%로 불어나면 납입 시점과 관계없이 연환산 수익률은 10%"""
    data = growth_data(years=3, annual=0.10)
    r = Backtester(data=data, initial_capital=10_000, position_size=1_000,
                   monthly_contribution=1_000, buy_hold_splits=12).run()
    assert r['buy_hold_cagr'] == pytest.approx(10.0, abs=0.05)
    # 납입이 한 번뿐이면 일반 CAGR과 같다
    lump = Backtester(data=data, initial_capital=10_000, position_size=10_000,
                      monthly_contribution=0, buy_hold_splits=1).run()
    assert lump['buy_hold_cagr'] == pytest.approx(10.0, abs=0.05)


def test_max_drawdown_excludes_deposits():
    """4번: 가격이 50% 빠지면 매달 입금이 들어와도 최대 낙폭은 -50%로 잡힌다"""
    index = pd.bdate_range('2020-01-01', periods=500)
    prices = np.where(np.arange(500) < 100, 100.0, 50.0)
    data = make_data(prices, index, signal=1)  # 매일 매수 신호
    r = Backtester(data=data, initial_capital=1_000, position_size=1_000,
                   monthly_contribution=1_000, buy_hold_splits=12).run()
    assert r['max_drawdown_pct'] == pytest.approx(-50.0, abs=0.5)
    assert r['buy_hold_mdd'] == pytest.approx(-50.0, abs=0.5)
    # 입금일이 수익으로 잡히지 않으므로 변동성은 하락일 하루에서만 생긴다
    flat_after = r['portfolio_df']['daily_return'].iloc[101:]
    assert flat_after.abs().max() == pytest.approx(0.0, abs=1e-9)


def test_trading_logic_unchanged_without_contributions():
    """매매 결과(최종 평가액)는 수정 전후로 같다"""
    rng = np.random.default_rng(0)
    index = pd.bdate_range('2020-01-01', periods=400)
    prices = 100 * np.cumprod(1 + rng.normal(0, 0.02, 400))
    signal = (rng.random(400) < 0.1).astype(int)
    data = make_data(prices, index, signal=signal)
    r = Backtester(data=data, initial_capital=10_000, position_size=1_000,
                   use_trailing_stop=True, trailing_stop_pct=10).run()
    # 같은 규칙을 직접 계산한 값과 대조
    cash, lots = 10_000.0, []
    for p, s in zip(prices, signal):
        if s >= 1 and cash >= 1_000:
            lots.append([1_000 / p, p]); cash -= 1_000
        keep = []
        for sh, pk in lots:
            pk = max(pk, p)
            if (p - pk) / pk <= -0.10:
                cash += sh * p
            else:
                keep.append([sh, pk])
        lots = keep
    expected = cash + sum(sh for sh, _ in lots) * prices[-1]
    assert r['final_value'] == pytest.approx(expected)


def test_xirr_handles_very_long_history():
    """80년이 넘는 기간에서도 IRR 계산이 오버플로/0으로 나누기 오류 없이 끝난다 (PR #18 리뷰)"""
    rate = _xirr([('1940-01-01', -10_000), ('2026-01-01', 20_000)])
    years = (pd.Timestamp('2026-01-01') - pd.Timestamp('1940-01-01')).days / 365.25
    assert rate == pytest.approx((2 ** (1 / years) - 1) * 100, abs=1e-6)
    # 100년 구간에서 큰 손실/고수익 및 다중 현금흐름도 정확히 계산된다
    years_100 = (pd.Timestamp('2026-01-01') - pd.Timestamp('1926-01-01')).days / 365.25
    assert _xirr([('1926-01-01', -10_000), ('2026-01-01', 1)]) == pytest.approx(
        ((1 / 10_000) ** (1 / years_100) - 1) * 100, abs=1e-6
    )
    assert _xirr([('1926-01-01', -1), ('2026-01-01', 1e9)]) == pytest.approx(
        (1e9 ** (1 / years_100) - 1) * 100, rel=1e-6
    )
    # 100년+ 다중 납입: 연 8% 복리 성장 검증
    dates = ['1920-01-01', '1970-01-01', '2000-01-01']
    end_date = pd.Timestamp('2026-01-01')
    target_r = 0.08
    final_val = sum(
        1_000 * (1 + target_r) ** ((end_date - pd.Timestamp(d)).days / 365.25)
        for d in dates
    )
    flows = [(d, -1_000) for d in dates] + [(end_date, final_val)]
    assert _xirr(flows) == pytest.approx(target_r * 100, abs=1e-6)


def test_xirr_handles_very_short_period_with_large_gain_and_drop():
    """단기 고수익(1일 +3%, +20%) 및 단기 급락(1일 -5%)도 상·하한에 잘리지 않고 근을 찾는다"""
    # 1일 +3% (연환산 약 4,884,132.44%)
    rate_3pct = _xirr([('2026-01-01', -10_000), ('2026-01-02', 10_300)])
    assert rate_3pct == pytest.approx((1.03 ** 365.25 - 1) * 100, rel=1e-6)

    # 1일 +20% (기존 선형 상한 1e15를 훨씬 초과하는 연환산 수익률)
    rate_20pct = _xirr([('2026-01-01', -10_000), ('2026-01-02', 12_000)])
    assert rate_20pct == pytest.approx((1.20 ** 365.25 - 1) * 100, rel=1e-6)

    # 1일 -5% (기존 선형 하한 -0.9999보다 낮은 연환산 수익률)
    rate_drop = _xirr([('2026-01-01', -10_000), ('2026-01-02', 9_500)])
    assert rate_drop == pytest.approx((0.95 ** 365.25 - 1) * 100, abs=1e-6)


def test_xirr_multi_cashflow_accuracy():
    """여러 시점의 납입·중도 인출 및 마지막 날 납입이 포함된 다중 현금흐름의 IRR을 정확히 계산한다"""
    end_date = pd.Timestamp('2025-01-01')
    target_r = 0.12
    # 납입(-), 중도 인출(+), 마지막 날 납입(-) 포함
    intermediate = [
        ('2022-01-01', -10_000),
        ('2022-07-01', -5_000),
        ('2023-06-15', 3_000),
        ('2024-03-01', -2_000),
        ('2025-01-01', -1_000),
    ]
    final_val = -sum(
        amt * (1 + target_r) ** ((end_date - pd.Timestamp(d)).days / 365.25)
        for d, amt in intermediate
    )
    flows = intermediate + [(end_date, final_val)]
    assert _xirr(flows) == pytest.approx(target_r * 100, abs=1e-6)


def test_xirr_edge_cases_return_zero():
    """현금흐름 2건 미만, 기간 0일, 모두 양수/음수일 때는 0.0을 반환한다"""
    assert _xirr([]) == 0.0
    assert _xirr([('2026-01-01', -10_000)]) == 0.0
    assert _xirr([('2026-01-01', -10_000), ('2026-01-02', 0)]) == 0.0
    assert _xirr([('2026-01-01', -10_000), ('2026-01-01', 12_000)]) == 0.0
    assert _xirr([('2026-01-01', 1_000), ('2027-01-01', 2_000)]) == 0.0
    assert _xirr([('2026-01-01', -1_000), ('2027-01-01', -2_000)]) == 0.0
    assert _xirr([('2026-01-01', -10_000), ('2027-01-01', 10_000)]) == pytest.approx(0.0, abs=1e-9)
