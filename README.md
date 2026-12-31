# psystat 백테스트 기록

[psystat 블로그](https://psystat.tistory.com)에 올린 백테스트 글의 코드와 데이터를 모아 둔 저장소다.
글마다 폴더 하나를 두고, 저장된 가격으로 돌리면 글과 같은 숫자가 나오게 한다.

## 글 목록

| 글 | 기준일 | 폴더 | 내용 |
|---|---|---|---|
| [243. 표준편차 매매법 QLD 20년 백테스트, 떨어질 때만 사면 적립식을 이길까](https://psystat.tistory.com/243) | 2026-12-23 | [research/stddev_dip_buy](research/stddev_dip_buy) | 표준편차 매매법(하락일 매수)과 트레일링 스톱, QLD·QQQ |
| [248. TQQQ 한 번에 살까 나눠 살까: QQQ·QLD·TQQQ 실제 데이터로 5년씩 돌려 봤다](https://psystat.tistory.com/248) | 2026-12-24 | [research/lump_vs_dca](research/lump_vs_dca) | QQQ·QLD·TQQQ 한 번에 넣기 vs 매달 나눠 넣기 |
| [249. 연금저축 중도해지, 세액공제 16.5%면 손해 없을까 — 600만원·10년 계산](https://psystat.tistory.com/249) | 2026-12-31 | [research/pension_savings_before_house](research/pension_savings_before_house) | 연금저축 중도해지 vs 일반계좌 세후 비교, 세액공제 16.5%·13.2%·국내·해외형 ETF·600만원 |

## 폴더 구조

```
investment/
├── research/                글 하나당 폴더 하나
│   ├── stddev_dip_buy/      243번 글 (run.py, data/, results.json, README.md)
│   ├── lump_vs_dca/         248번 글
│   ├── pension_savings_before_house/  연금저축 중도해지 계산 (기준일 2026-12-31)
│   └── _template/           새 글 폴더를 만들 때 복사하는 틀
├── common/                  여러 글이 같이 쓰는 코드
│   ├── prices.py            가격 CSV 읽기·저장, yfinance로 받기
│   └── metrics.py           CAGR, IRR(xirr), 입금을 뺀 수익률(TWR), 최대 낙폭, 변동성
├── strategies/
│   └── stddev/              표준편차 매매법 엔진 (신호, 매수·매도, 트레일링 스톱, 적립식 비교)
├── tests/                   엔진과 공통 코드 테스트
└── legacy/dashboard/        예전 Streamlit 대시보드 (보관용, 지금은 안 씀)
```

각 글 폴더에는 같은 네 가지를 둔다.

- `README.md`: 글 링크, 실행 방법, 데이터 출처와 기준일, 계산 방법과 가정
- `run.py`(또는 글 이름의 스크립트): 결과를 다시 계산하는 코드
- `data/`: 글을 쓸 때 쓴 가격 CSV (`Date,Close`)
- `results.json`: 글을 쓸 때 나온 결과

## 실행

```bash
git clone https://github.com/stat17-hb/investment.git
cd investment
pip install -r requirements.txt

python research/stddev_dip_buy/run.py      # 243번 글
python research/lump_vs_dca/lump_vs_dca.py  # 248번 글
python research/pension_savings_before_house/pension_savings_sim.py  # 연금저축 중도해지 계산
```

`--download`를 주면 yfinance로 가격을 새로 받는다. 수정주가는 배당이 나올 때마다 조금씩 바뀌므로, 새로 받으면 숫자가 글과 조금 다를 수 있다.

테스트:

```bash
python -m pytest
```

## 새 글을 추가할 때

1. `cp -r research/_template research/<새 폴더>`로 틀을 복사한다.
2. `run.py`에 계산을 쓰고, 쓴 가격을 `data/`에 저장한다. 공통 계산은 `common/`의 함수를 쓴다.
3. 결과를 `results.json`으로 남긴다: `python research/<새 폴더>/run.py > research/<새 폴더>/results.json`
4. `README.md`에 글 링크, 기준일, 계산 방법을 적고, 이 파일의 글 목록에 한 줄을 더한다.

비교 기준: 실제 ETF를 살 수 있었던 기간만 쓰고, 같은 기간·같은 원금·같은 비용으로 맞추며, 시작 시점을 여러 개 잡아 본다.

## 면책

과거 기록일 뿐이며 특정 상품을 사거나 팔라는 뜻이 아니다. 수수료·세금·환전 비용은 글마다 따로 적은 가정만 반영했다.
