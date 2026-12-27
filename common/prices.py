"""
가격 데이터 불러오기·저장

글마다 쓴 가격은 research/<글 폴더>/data/ 에 CSV로 저장해 둔다.
CSV 형식: 첫 열 Date(YYYY-MM-DD), 둘째 열 Close(수정주가). 금리 파일은 Close 대신 Yield 열을 쓸 수 있다.
"""
from pathlib import Path

import pandas as pd


def load_close(path, column=None) -> pd.Series:
    """CSV 한 개에서 종가 시리즈를 읽는다. 열 이름을 안 주면 Close, Yield, 둘째 열 순서로 찾는다."""
    df = pd.read_csv(path, index_col=0, parse_dates=True)
    if column is None:
        column = next((c for c in ("Close", "Yield") if c in df.columns), df.columns[0])
    s = df[column].astype(float).dropna()
    s.index = pd.to_datetime(s.index).tz_localize(None).normalize() if s.index.tz is not None else pd.to_datetime(s.index).normalize()
    s = s[~s.index.duplicated(keep="last")].sort_index()
    s.name = Path(path).stem
    return s


def load_closes(data_dir, tickers, start=None, end=None) -> pd.DataFrame:
    """data_dir/<티커>.csv 들을 읽어 날짜를 맞춘 표로 만든다 (모든 종목 값이 있는 날만)."""
    df = pd.DataFrame({t: load_close(Path(data_dir) / f"{t}.csv") for t in tickers})
    if start is not None:
        df = df[df.index >= pd.Timestamp(start)]
    if end is not None:
        df = df[df.index <= pd.Timestamp(end)]
    return df.dropna()


def download_close(ticker, start="1990-01-01", end=None) -> pd.Series:
    """yfinance로 수정주가(분할·배당 반영) 종가를 받는다. yfinance 설치가 필요하다."""
    import yfinance as yf

    hist = yf.Ticker(ticker).history(start=start, end=end, auto_adjust=True)
    s = hist["Close"].astype(float)
    s.index = s.index.tz_localize(None).normalize()
    s.name = ticker
    return s


def save_close(series, path, column="Close") -> None:
    """종가 시리즈를 Date,Close 형식 CSV로 저장한다."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    out = series.rename(column).to_frame()
    out.index.name = "Date"
    out.to_csv(path)
