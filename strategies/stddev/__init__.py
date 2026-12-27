"""표준편차 매매법 엔진 (psystat 243번 글).

    from strategies.stddev import StandardDeviationStrategy, Backtester
"""
from .backtest import Backtester
from .strategy import StandardDeviationStrategy

__all__ = ["Backtester", "StandardDeviationStrategy"]
