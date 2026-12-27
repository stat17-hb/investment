"""(글 제목) 백테스트.

새 글 폴더를 만들 때 이 폴더를 통째로 복사해 이름을 바꾼다.
    cp -r research/_template research/<새 폴더>

실행 (저장소 루트에서):
    python research/<새 폴더>/run.py
    python research/<새 폴더>/run.py --download
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from common.metrics import cagr, max_drawdown  # noqa: E402
from common.prices import download_close, load_closes, save_close  # noqa: E402

TICKERS = ["QQQ"]
START = None          # 실제로 살 수 있었던 첫날 (예: 상장일)
END = "2026-12-31"    # 글의 기준일


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--download", action="store_true", help="yfinance로 가격을 새로 받아 data/에 저장")
    args = ap.parse_args()
    if args.download:
        for t in TICKERS:
            save_close(download_close(t), HERE / "data" / f"{t}.csv")
    px = load_closes(HERE / "data", TICKERS, START, END)

    res = {}
    for t in TICKERS:
        value = 10000 * px[t] / px[t].iloc[0]  # 예시: 첫날 1만 달러를 넣고 보유
        res[t] = dict(cagr_pct=round(cagr(value), 2), mdd_pct=round(max_drawdown(value), 1))
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
