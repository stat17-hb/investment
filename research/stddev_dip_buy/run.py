"""표준편차 매매법(하락일 매수) 백테스트: QLD·QQQ.

psystat 243번 글 "표준편차 매매법 QLD 20년 백테스트, 떨어질 때만 사면 적립식을 이길까"의 숫자를 다시 계산한다.
기본은 data/ 폴더에 저장한 가격(2026-12-23 종가까지)을 쓴다.

실행 (저장소 루트에서):
    python research/stddev_dip_buy/run.py              # 저장된 가격으로 계산
    python research/stddev_dip_buy/run.py --download   # yfinance로 새로 받아 계산
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from common.prices import download_close, load_close  # noqa: E402
from strategies.stddev import Backtester, StandardDeviationStrategy  # noqa: E402

TICKERS = ["QLD", "QQQ"]
END = "2026-12-23"   # 글의 기준일
LOOKBACK = 252       # 표준편차 계산 기간(거래일)

# 앱 기본값: 시작 1만 달러, 신호마다 1천 달러, 매달 1천 달러 납입, 적립식은 매달 첫 거래일
BASE = dict(
    initial_capital=10000, position_size=1000, position_sizing_method="fixed",
    sigma_level=1, use_take_profit=False, take_profit_pct=900, use_ma_exit=False,
    use_stop_loss=False, stop_loss_pct=10, use_trailing_stop=True, trailing_stop_pct=30,
    cooldown_months=0, buy_hold_splits=240, buy_hold_use_risk_mgmt=False,
    buy_hold_timing="first", monthly_contribution=1000,
)
SCENARIOS = {
    "1sigma_no_ts": dict(use_trailing_stop=False),
    "2sigma_no_ts": dict(sigma_level=2, use_trailing_stop=False),
    "1sigma_ts30": dict(),                       # 앱 기본값
    "2sigma_ts30": dict(sigma_level=2),
}


def load(ticker, download):
    if download:
        s = download_close(ticker)
    else:
        s = load_close(HERE / "data" / f"{ticker}.csv")
    return s[s.index <= END].to_frame("Close")


def run_ticker(ticker, download=False):
    strat = StandardDeviationStrategy(load(ticker, download), lookback_period=LOOKBACK)
    data = strat.data
    out = {"period": [str(data.index[0].date()), str(data.index[-1].date())], "dca_monthly": None}

    for name, over in SCENARIOS.items():
        r = Backtester(data=data, **{**BASE, **over}).run()
        p = r["portfolio_df"]
        sells = r["trades_df"]["sell_reason"] if len(r["trades_df"]) else pd.Series(dtype=str)
        out[name] = dict(
            final_value=round(float(r["final_value"])),
            contributed=round(float(r["total_contributed"])),
            irr_pct=round(float(r["cagr"]), 2),
            mdd_pct=round(float(r["max_drawdown_pct"]), 1),
            avg_cash_pct=round(float((p["cash"] / p["total_value"]).mean() * 100), 1),
            buys=int(r["buy_count"]),
            trailing_stop_sells=int(sells.str.startswith("Trailing Stop").sum()),
        )
        if name == "1sigma_ts30":  # 적립식(매달 첫 거래일, 시작금 포함 전부 투자)은 시나리오와 무관하게 같다
            out["dca_monthly"] = dict(
                final_value=round(float(r["buy_hold_final_value"])),
                contributed=round(float(r["buy_hold_total_contributed"])),
                irr_pct=round(float(r["buy_hold_cagr"]), 2),
                mdd_pct=round(float(r["buy_hold_mdd"]), 1),
            )

    # 신호 횟수, 신호 뒤 N거래일 수익률, 정규분포 대비 꼬리
    sig = data["Signal"]
    years = len(data) / 252
    out["signals"] = dict(
        per_year_1sigma=round(float((sig >= 1).sum() / years), 1),
        per_year_2sigma=round(float((sig == 2).sum() / years), 1),
    )
    close = data["Close"]
    fwd = {}
    for n in (20, 60, 250):
        f = (close.shift(-n) / close - 1).dropna() * 100
        fwd[str(n)] = dict(
            any_day=round(float(f.mean()), 1),
            after_1sigma=round(float(f[sig.reindex(f.index) >= 1].mean()), 1),
            after_2sigma=round(float(f[sig.reindex(f.index) == 2].mean()), 1),
        )
    out["forward_mean_return_pct"] = fwd
    z = (data["Returns"] / data["Daily_Std_Dev"].shift(1)).dropna()
    out["tail_pct"] = {
        f"le_-{k}sigma": dict(actual=round(float((z <= -k).mean() * 100), 2), normal=nrm)
        for k, nrm in ((1, 15.87), (2, 2.28), (3, 0.13))
    }
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--download", action="store_true", help="yfinance로 가격을 새로 받는다")
    args = ap.parse_args()
    res = {t: run_ticker(t, args.download) for t in TICKERS}
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
