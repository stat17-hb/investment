"""
백테스트 지표 공통 함수

연 수익률(CAGR, IRR), 입금 효과를 뺀 일간 수익률(TWR), 최대 낙폭, 변동성.
새 글의 스크립트와 strategies/ 엔진이 같이 쓴다.
"""
import math

import numpy as np
import pandas as pd


import math

import pandas as pd
import numpy as np


def logsumexp(values) -> float:
    """수치 오버플로/언더플로 없이 log(sum(exp(v)))를 계산한다."""
    m = max(values)
    return m + math.log(sum(math.exp(v - m) for v in values))


def xirr(cash_flows) -> float:
    """금액 가중 연환산 수익률(IRR, 연 %)을 계산한다.

    cash_flows: (날짜, 금액) 목록. 납입은 음수, 마지막 평가액은 양수.
    납입이 처음 한 번뿐이면 일반 CAGR과 같은 값이 된다.
    """
    flows = [(pd.Timestamp(d), float(a)) for d, a in cash_flows if a != 0]
    if len(flows) < 2 or not any(a > 0 for _, a in flows) or not any(a < 0 for _, a in flows):
        return 0.0
    d_end = max(d for d, _ in flows)
    d0 = min(d for d, _ in flows)
    if (d_end - d0).days <= 0:
        return 0.0

    # r 대신 k = log(1 + r)로 치환해 로그 공간에서 미래가치(FV)의 부호를 비교한다.
    # 양수·음수 항을 logsumexp로 합산하므로 80년+ 장기 구간이나 단기 고수익/급락 구간에서도
    # 지수 오버플로/언더플로나 클램핑 왜곡 없이 근을 찾을 수 있다.
    pos = [(math.log(a), (d_end - d).days / 365.25) for d, a in flows if a > 0]
    neg = [(math.log(-a), (d_end - d).days / 365.25) for d, a in flows if a < 0]

    def log_fv_diff(k: float) -> float:
        log_pos = logsumexp([la + k * t for la, t in pos])
        log_neg = logsumexp([la + k * t for la, t in neg])
        return log_pos - log_neg

    def same_sign(a: float, b: float) -> bool:
        return (a > 0 and b > 0) or (a < 0 and b < 0)

    # 극단적인 단기 고수익/급락 구간에서도 근을 감쌀 수 있도록 필요 시 ±1000까지 동적으로 확장한다.
    lo, hi = -10.0, 1.0
    max_k = 1000.0
    f_lo, f_hi = log_fv_diff(lo), log_fv_diff(hi)

    while same_sign(f_lo, f_hi) and (hi < max_k or lo > -max_k):
        if abs(f_hi) < abs(f_lo) and hi < max_k:
            hi = min(hi * 2, max_k)
            f_hi = log_fv_diff(hi)
        elif lo > -max_k:
            lo = max(lo * 2, -max_k)
            f_lo = log_fv_diff(lo)
        else:
            hi = min(hi * 2, max_k)
            f_hi = log_fv_diff(hi)

    if same_sign(f_lo, f_hi):
        return 0.0
    if f_lo == 0.0:
        k = lo
    elif f_hi == 0.0:
        k = hi
    else:
        for _ in range(200):
            mid = (lo + hi) / 2
            if mid == lo or mid == hi:
                break
            f_mid = log_fv_diff(mid)
            if f_mid == 0.0:
                lo = hi = mid
                break
            if (f_lo > 0) == (f_mid > 0):
                lo, f_lo = mid, f_mid
            else:
                hi, f_hi = mid, f_mid
        k = (lo + hi) / 2

    try:
        return math.expm1(k) * 100
    except OverflowError:
        return float('inf')


def twr_daily_returns(values, flows) -> pd.Series:
    """입금 효과를 뺀 일간 수익률(시간 가중 수익률, TWR)

    r[t] = (V[t] - 입금[t]) / V[t-1] - 1
    납입금이 들어온 날 계좌가 불어난 만큼을 수익으로 세지 않는다.
    """
    values = pd.Series(values, dtype=float).reset_index(drop=True)
    flows = pd.Series(flows, dtype=float).reset_index(drop=True)
    prev = values.shift(1)
    returns = (values - flows) / prev - 1
    returns = returns.where(prev > 0)
    return returns.iloc[1:].replace([np.inf, -np.inf], np.nan).dropna()


def max_drawdown_from_returns(returns: pd.Series) -> float:
    """일간 수익률로 만든 수익률 지수의 최대 낙폭 (%)"""
    if len(returns) == 0:
        return 0.0
    index = pd.concat([pd.Series([1.0]), (1 + returns.reset_index(drop=True)).cumprod()], ignore_index=True)
    return float(((index - index.cummax()) / index.cummax()).min() * 100)


def cagr(values) -> float:
    """돈을 처음 한 번만 넣었을 때의 연평균 복리 수익률 (연 %).

    values: 날짜 인덱스를 가진 평가액 시리즈. 중간에 입금이 있으면 xirr를 쓴다.
    """
    values = pd.Series(values, dtype=float).dropna()
    if len(values) < 2 or values.iloc[0] <= 0:
        return 0.0
    years = (values.index[-1] - values.index[0]).days / 365.25
    if years <= 0:
        return 0.0
    return ((values.iloc[-1] / values.iloc[0]) ** (1 / years) - 1) * 100


def max_drawdown(values) -> float:
    """평가액(또는 수익률 지수) 시리즈의 최대 낙폭 (%). 입금이 섞였으면 twr_daily_returns를 먼저 쓴다."""
    values = pd.Series(values, dtype=float).dropna()
    if len(values) == 0:
        return 0.0
    return float(((values - values.cummax()) / values.cummax()).min() * 100)


def annual_volatility(returns, periods_per_year: int = 252) -> float:
    """일간 수익률의 연환산 변동성 (%)"""
    returns = pd.Series(returns, dtype=float).dropna()
    if len(returns) < 2:
        return 0.0
    return float(returns.std() * math.sqrt(periods_per_year) * 100)
