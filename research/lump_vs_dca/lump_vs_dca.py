"""QQQ·QLD·TQQQ: 한 번에 넣기 vs 매달 나눠 넣기 백테스트.

psystat 블로그 글의 숫자를 다시 계산하는 스크립트다.
기본은 data/ 폴더에 저장한 가격(2026-12-24 종가까지)을 쓴다.
--download 를 주면 yfinance로 새로 받는다(수정주가가 바뀌어 숫자가 조금 다를 수 있다).

실행:
    python lump_vs_dca.py              # 저장된 가격으로 계산
    python lump_vs_dca.py --download   # yfinance로 새로 받아 계산
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

TICKERS = ["QQQ", "QLD", "TQQQ"]
START = "2010-02-11"      # TQQQ 상장일: 세 ETF를 모두 살 수 있었던 첫날
END = "2026-12-24"        # 글의 기준일
PEAK = "2021-11-19"       # 나스닥100 2021년 고점
MONTHLY = 1000            # 나눠 넣기 한 달 금액(달러)
DATA = Path(__file__).parent / "data"


# ---------- 데이터 ----------
def load_prices(download=False):
    if download:
        import yfinance as yf
        px = {}
        for t in TICKERS:
            px[t] = yf.Ticker(t).history(start="2009-01-01", end="2026-12-25", auto_adjust=True)["Close"]
        irx = yf.Ticker("^IRX").history(start="2009-01-01", end="2026-12-25")["Close"]
        df = pd.DataFrame(px)
        df.index = df.index.tz_localize(None).normalize()
        irx.index = irx.index.tz_localize(None).normalize()
    else:
        df = pd.DataFrame({t: pd.read_csv(DATA / f"{t}.csv", index_col=0, parse_dates=True)["Close"] for t in TICKERS})
        irx = pd.read_csv(DATA / "IRX.csv", index_col=0, parse_dates=True)["Yield"]
    df = df[(df.index >= START) & (df.index <= END)].dropna()
    # 미국 3개월 국채 금리(연 %)를 거래일 하루 이자율로
    rf = (irx.reindex(df.index).ffill() / 100 / 252).fillna(0)
    return df, rf


# ---------- 핵심 계산 ----------
def first_trading_days(idx):
    """매달 첫 거래일."""
    s = pd.Series(idx, index=idx)
    return s.groupby([idx.year, idx.month]).first().tolist()


def lump_sum(price, money):
    """첫날 종가에 전부 산다. 날짜별 계좌 평가액."""
    return money * price / price.iloc[0]


def split_buy(price, rf, money, monthly=MONTHLY):
    """첫날 money를 들고 시작해 매달 첫 거래일 종가에 monthly씩 산다.
    안 산 돈은 3개월 국채 금리를 받는 현금으로 둔다. 날짜별 계좌 평가액."""
    buy_days = set(first_trading_days(price.index))
    cash, units, value = float(money), 0.0, []
    for day, p in price.items():
        cash *= 1 + rf.loc[day]
        if day in buy_days and cash > 0:
            amount = min(monthly, cash)
            units += amount / p
            cash -= amount
        value.append(units * p + cash)
    return pd.Series(value, index=price.index)


# ---------- 지표 ----------
def cagr(v):
    years = (v.index[-1] - v.index[0]).days / 365.25
    return (v.iloc[-1] / v.iloc[0]) ** (1 / years) - 1


def max_drawdown(v):
    return (v / v.cummax() - 1).min()


def longest_underwater(v):
    under = (v / v.cummax() - 1) < 0
    return int(under.groupby((under != under.shift()).cumsum()).sum().max())


def xirr(flows):
    """flows: [(날짜, 금액)], 넣은 돈은 음수, 마지막 평가액은 양수."""
    t0 = flows[0][0]
    t = np.array([(d - t0).days / 365.25 for d, _ in flows])
    a = np.array([x for _, x in flows])
    lo, hi = -0.99, 10.0
    for _ in range(200):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if (a / (1 + mid) ** t).sum() > 0 else (lo, mid)
    return mid


def new_money_dca(price, monthly=MONTHLY):
    """1부 상자: 매달 새 돈 monthly를 넣는 적립식. (최종 평가액, 넣은 돈, IRR)."""
    days = first_trading_days(price.index)
    units = sum(monthly / price.loc[d] for d in days)
    final = units * price.iloc[-1]
    flows = [(d, -monthly) for d in days] + [(price.index[-1], final)]
    return final, monthly * len(days), xirr(flows)


# ---------- 글의 각 부 ----------
def part1(df):
    out = {}
    for t in TICKERS:
        v = df[t]
        final, invested, irr = new_money_dca(v)
        out[t] = dict(multiple=round(v.iloc[-1] / v.iloc[0], 2), cagr=round(cagr(v) * 100, 1),
                      mdd=round(max_drawdown(v) * 100, 1), longest_underwater_days=longest_underwater(v),
                      new_money_dca_final=round(final), new_money_dca_invested=invested,
                      new_money_dca_irr=round(irr * 100, 1))
    return out


def rolling(df, rf, years):
    """2부·4부: 매달 첫 거래일마다 시작해 years년 보유. 같은 돈으로 두 방식 비교."""
    months = 12 * years
    money = MONTHLY * months
    rows = []
    for start in first_trading_days(df.index):
        end = start + pd.DateOffset(years=years)
        if end > df.index[-1]:
            break
        w = df[(df.index >= start) & (df.index <= end)]
        for t in TICKERS:
            lump = lump_sum(w[t], money)
            split = split_buy(w[t], rf, money)
            rows.append(dict(start=start, ticker=t, lump=lump.iloc[-1] / money, split=split.iloc[-1] / money,
                             lump_mdd=max_drawdown(lump), split_mdd=max_drawdown(split),
                             lump_min=lump.min() / money, split_min=split.min() / money))
    r = pd.DataFrame(rows)
    out = {}
    for t, g in r.groupby("ticker"):
        out[t] = dict(starts=len(g), lump_win_pct=round((g.lump > g.split).mean() * 100, 1),
                      lump_median=round(g.lump.median(), 2), split_median=round(g.split.median(), 2),
                      lump_worst=round(g.lump.min(), 2), split_worst=round(g.split.min(), 2),
                      lump_mdd_median=round(g.lump_mdd.median() * 100, 1), split_mdd_median=round(g.split_mdd.median() * 100, 1),
                      lump_below_half_pct=round((g.lump_min < 0.5).mean() * 100, 1),
                      split_below_half_pct=round((g.split_min < 0.5).mean() * 100, 1),
                      split_win_starts=[d.strftime("%Y-%m") for d in g[g.split > g.lump].start])
    return out


def part3(df, rf):
    """3부: 2021년 11월 고점에 6만 2천 달러로 시작."""
    w = df[df.index >= PEAK]
    money = MONTHLY * len(first_trading_days(w.index))
    out = {"money": money}
    for t in TICKERS:
        lump, split = lump_sum(w[t], money), split_buy(w[t], rf, money)
        out[t] = dict(lump_final=round(lump.iloc[-1]), lump_return=round((lump.iloc[-1] / money - 1) * 100, 1),
                      split_final=round(split.iloc[-1]), split_return=round((split.iloc[-1] / money - 1) * 100, 1),
                      lump_on_2022_12_28=round(lump.loc["2022-12-28"]), split_on_2022_12_28=round(split.loc["2022-12-28"]))
    return out


def part5(df):
    """5부: 연도별 수익률. QQQ×3 과 TQQQ 실제."""
    yearly = df.groupby(df.index.year).last()
    prev = yearly.shift(1)
    ret = (yearly / prev - 1).dropna() * 100
    return {int(y): dict(QQQ=round(r.QQQ, 1), QQQx3=round(r.QQQ * 3, 1), TQQQ=round(r.TQQQ, 1)) for y, r in ret.iterrows()}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--download", action="store_true", help="yfinance로 가격을 새로 받는다")
    args = ap.parse_args()
    df, rf = load_prices(args.download)
    result = {"period": [str(df.index[0].date()), str(df.index[-1].date())],
              "part1_since_2010": part1(df),
              "part2_4_rolling_3y": rolling(df, rf, 3),
              "part2_4_rolling_5y": rolling(df, rf, 5),
              "part3_peak_2021": part3(df, rf),
              "part5_yearly": part5(df)}
    print(json.dumps(result, ensure_ascii=False, indent=1))
