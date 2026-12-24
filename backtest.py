"""
백테스트 엔진
"""
import math

import pandas as pd
import numpy as np


def _logsumexp(values) -> float:
    """수치 오버플로/언더플로 없이 log(sum(exp(v)))를 계산한다."""
    m = max(values)
    return m + math.log(sum(math.exp(v - m) for v in values))


def _xirr(cash_flows) -> float:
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
    # 양수·음수 항을 _logsumexp로 합산하므로 80년+ 장기 구간이나 단기 고수익/급락 구간에서도
    # 지수 오버플로/언더플로나 클램핑 왜곡 없이 근을 찾을 수 있다.
    pos = [(math.log(a), (d_end - d).days / 365.25) for d, a in flows if a > 0]
    neg = [(math.log(-a), (d_end - d).days / 365.25) for d, a in flows if a < 0]

    def log_fv_diff(k: float) -> float:
        log_pos = _logsumexp([la + k * t for la, t in pos])
        log_neg = _logsumexp([la + k * t for la, t in neg])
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


def _twr_daily_returns(values, flows) -> pd.Series:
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


def _max_drawdown_from_returns(returns: pd.Series) -> float:
    """일간 수익률로 만든 수익률 지수의 최대 낙폭 (%)"""
    if len(returns) == 0:
        return 0.0
    index = pd.concat([pd.Series([1.0]), (1 + returns.reset_index(drop=True)).cumprod()], ignore_index=True)
    return float(((index - index.cummax()) / index.cummax()).min() * 100)


class Backtester:
    """
    표준편차 매매법 백테스트

    전략:
    - 1σ 또는 2σ 하락 시 매수
    - 매도 조건: 일정 수익률 달성 또는 이동평균선 회귀
    """

    def __init__(
        self,
        data: pd.DataFrame,
        initial_capital: float = 10000,
        position_size: float = None,
        position_sizing_method: str = "fixed",
        cash_allocation_pct: float = None,
        sigma_level: int = 1,
        use_take_profit: bool = False,
        take_profit_pct: float = 10.0,
        use_ma_exit: bool = True,
        use_stop_loss: bool = False,
        stop_loss_pct: float = 5.0,
        use_trailing_stop: bool = False,
        trailing_stop_pct: float = 10.0,
        cooldown_months: int = 0,
        buy_hold_splits: int = 1,
        buy_hold_use_risk_mgmt: bool = False,
        buy_hold_timing: str = "first",
        monthly_contribution: float = 0.0,
        buy_hold_invest_all_contributions: bool = True
    ):
        """
        Args:
            data: 전략이 적용된 데이터 (StandardDeviationStrategy.data)
            initial_capital: 초기 자본금
            position_size: 1회 매수 금액 (고정 금액 방식일 때)
            position_sizing_method: 포지션 사이징 방식 ("fixed" 또는 "dynamic")
            cash_allocation_pct: 현금 대비 매수 비율 (동적 방식일 때, %)
            sigma_level: 매수 기준 (1 또는 2)
            use_take_profit: 목표 수익률 사용 여부
            take_profit_pct: 목표 수익률 (%) - 계좌 전체 수익률 기준
            use_ma_exit: 이동평균선 회귀 시 매도 여부
            use_stop_loss: 손절선 사용 여부
            stop_loss_pct: 손절 비율 (%)
            use_trailing_stop: 트레일링 스톱 사용 여부
            trailing_stop_pct: 트레일링 스톱 비율 (%)
            cooldown_months: 손절 후 매수 대기 기간 (개월)
            buy_hold_splits: Buy & Hold 분할 매수 횟수
            buy_hold_use_risk_mgmt: Buy & Hold에도 위험 관리 적용 여부
            buy_hold_timing: Buy & Hold 매수 시점 ("first": 첫 거래일, "mid": 중순, "last": 마지막 거래일)
            monthly_contribution: 매월 첫 거래일에 계좌에 추가되는 납입금 (기본 0)
            buy_hold_invest_all_contributions: 월 납입금이 있을 때 Buy & Hold가 시작 자본과
                모든 월 납입금을 투자할지 여부 (기본 True). False면 이전 방식대로
                분할 매수 기간(buy_hold_splits) 동안 1회 매수 금액만 산다.
        """
        self.data = data.copy()
        self.initial_capital = initial_capital
        self.position_sizing_method = position_sizing_method
        self.position_size = position_size if position_sizing_method == "fixed" else None
        self.cash_allocation_pct = cash_allocation_pct if position_sizing_method == "dynamic" else None
        self.sigma_level = sigma_level
        self.use_take_profit = use_take_profit
        self.take_profit_pct = take_profit_pct / 100
        self.use_ma_exit = use_ma_exit
        self.use_stop_loss = use_stop_loss
        self.stop_loss_pct = stop_loss_pct / 100
        self.use_trailing_stop = use_trailing_stop
        self.trailing_stop_pct = trailing_stop_pct / 100
        self.cooldown_months = cooldown_months
        self.buy_hold_splits = buy_hold_splits
        self.buy_hold_use_risk_mgmt = buy_hold_use_risk_mgmt
        self.buy_hold_timing = buy_hold_timing
        self.monthly_contribution = monthly_contribution
        self.buy_hold_invest_all_contributions = buy_hold_invest_all_contributions

        self.positions = []
        self.trades = []
        self.portfolio_value = []
        self.total_invested = 0  # 총 매수 금액
        self.buy_count = 0  # 총 매수 횟수
        self.last_stop_loss_date = None  # 마지막 손절 발생 일자
        self.total_contributed = self.initial_capital  # 누적 납입 자본
        self.cash_flows = []  # (날짜, -납입금) — IRR 계산용 (납입은 음수)

    def run(self) -> dict:
        """백테스트 실행"""
        self.total_contributed = self.initial_capital
        cash = self.initial_capital
        holdings = []  # (매수가격, 수량, 매수일자)
        last_contribution_month = None
        self.cash_flows = []

        for i, row in enumerate(self.data.itertuples()):
            idx = row.Index
            current_price = row.Close
            signal = row.Signal
            ma_20 = row.MA_20
            day_flow = self.initial_capital if i == 0 else 0.0

            idx_timestamp = pd.to_datetime(idx, errors='coerce')
            current_month = idx_timestamp.to_period('M') if not pd.isna(idx_timestamp) else None
            if (
                self.monthly_contribution > 0
                and current_month is not None
                and current_month != last_contribution_month
            ):
                cash += self.monthly_contribution
                self.total_contributed += self.monthly_contribution
                last_contribution_month = current_month
                day_flow += self.monthly_contribution

            if day_flow:
                self.cash_flows.append((idx, -day_flow))

            # 매수 조건 체크
            buy_signal = False
            if self.sigma_level == 1 and signal >= 1:
                buy_signal = True
            elif self.sigma_level == 2 and signal == 2:
                buy_signal = True

            # 손절 후 쿨다운 기간 체크
            in_cooldown = False
            if self.cooldown_months > 0 and self.last_stop_loss_date is not None:
                # 손절 후 N개월 지났는지 확인
                cooldown_end_date = self.last_stop_loss_date + pd.DateOffset(months=self.cooldown_months)
                if idx < cooldown_end_date:
                    in_cooldown = True

            # 매수 실행 (쿨다운 기간 중에는 매수 금지)
            if buy_signal and not in_cooldown:
                # 포지션 사이즈 계산
                if self.position_sizing_method == "fixed":
                    # 고정 금액 방식
                    buy_amount = self.position_size
                else:
                    # 동적 방식: 현금의 n% 투입
                    buy_amount = cash * (self.cash_allocation_pct / 100)

                # 현금이 충분한지 확인
                if cash >= buy_amount:
                    shares = buy_amount / current_price
                    holdings.append({
                        'buy_price': current_price,
                        'shares': shares,
                        'buy_date': idx,
                        'buy_signal': signal,
                        'peak_price': current_price  # 트레일링 스톱용 최고가
                    })
                    cash -= buy_amount
                    self.total_invested += buy_amount  # 총 매수 금액 누적
                    self.buy_count += 1  # 총 매수 횟수 증가

            # 계좌 전체 수익률 기준 목표 수익률 체크 (우선 순위 최상위)
            if self.use_take_profit and holdings:
                holdings_value = sum([h['shares'] * current_price for h in holdings])
                total_value = cash + holdings_value
                base_capital = self.total_contributed if self.total_contributed > 0 else self.initial_capital
                account_profit_pct = (total_value - base_capital) / base_capital

                # 계좌 전체 수익률이 목표치에 도달하면 모든 포지션 일괄 청산
                if account_profit_pct >= self.take_profit_pct:
                    for position in holdings:
                        profit_pct = (current_price - position['buy_price']) / position['buy_price']
                        sell_amount = position['shares'] * current_price
                        cash += sell_amount

                        # 거래 기록
                        self.trades.append({
                            'buy_date': position['buy_date'],
                            'sell_date': idx,
                            'buy_price': position['buy_price'],
                            'sell_price': current_price,
                            'shares': position['shares'],
                            'profit_pct': profit_pct * 100,
                            'profit_amount': sell_amount - (position['shares'] * position['buy_price']),
                            'sell_reason': f'Take Profit (Account: {account_profit_pct*100:.1f}%)',
                            'holding_days': (idx - position['buy_date']).days
                        })

                    # 모든 포지션 청산 완료
                    holdings = []

            # 개별 포지션 매도 조건 체크 (목표 수익률로 전체 청산되지 않은 경우)
            if holdings:
                new_holdings = []
                for position in holdings:
                    profit_pct = (current_price - position['buy_price']) / position['buy_price']
                    should_sell = False
                    sell_reason = ''
                    cooldown_triggered = False

                    # 최고가 업데이트 (트레일링 스톱용)
                    if current_price > position['peak_price']:
                        position['peak_price'] = current_price

                    # 1. 손절선 (Stop Loss)
                    if self.use_stop_loss and profit_pct <= -self.stop_loss_pct:
                        should_sell = True
                        sell_reason = 'Stop Loss'
                        cooldown_triggered = True

                    # 2. 트레일링 스톱 (Trailing Stop)
                    elif self.use_trailing_stop:
                        drawdown_from_peak = (current_price - position['peak_price']) / position['peak_price']
                        if drawdown_from_peak <= -self.trailing_stop_pct:
                            should_sell = True
                            sell_reason = 'Trailing Stop'
                            cooldown_triggered = True

                    # 3. 이동평균선 회귀 (MA20 돌파)
                    elif self.use_ma_exit and current_price > ma_20 and not pd.isna(ma_20):
                        if position['buy_price'] < ma_20:  # 매수가가 MA 아래였다면
                            should_sell = True
                            sell_reason = 'MA Cross'

                    if should_sell:
                        # 매도 실행
                        sell_amount = position['shares'] * current_price
                        cash += sell_amount

                        if cooldown_triggered:
                            self.last_stop_loss_date = idx  # 손절 발생 일자 기록

                        # 거래 기록
                        self.trades.append({
                            'buy_date': position['buy_date'],
                            'sell_date': idx,
                            'buy_price': position['buy_price'],
                            'sell_price': current_price,
                            'shares': position['shares'],
                            'profit_pct': profit_pct * 100,
                            'profit_amount': sell_amount - (position['shares'] * position['buy_price']),
                            'sell_reason': sell_reason,
                            'holding_days': (idx - position['buy_date']).days
                        })
                    else:
                        new_holdings.append(position)

                holdings = new_holdings

            # 포트폴리오 가치 계산
            holdings_value = sum([h['shares'] * current_price for h in holdings])
            total_value = cash + holdings_value

            self.portfolio_value.append({
                'date': idx,
                'cash': cash,
                'holdings_value': holdings_value,
                'total_value': total_value,
                'num_positions': len(holdings),
                'flow': day_flow
            })

        # 백테스트 종료 시 보유 중인 모든 포지션 청산
        if holdings:
            final_date = self.data.index[-1]
            final_price = self.data['Close'].iloc[-1]

            for position in holdings:
                profit_pct = (final_price - position['buy_price']) / position['buy_price']
                sell_amount = position['shares'] * final_price
                cash += sell_amount

                # 거래 기록
                self.trades.append({
                    'buy_date': position['buy_date'],
                    'sell_date': final_date,
                    'buy_price': position['buy_price'],
                    'sell_price': final_price,
                    'shares': position['shares'],
                    'profit_pct': profit_pct * 100,
                    'profit_amount': sell_amount - (position['shares'] * position['buy_price']),
                    'sell_reason': 'End of Backtest',
                    'holding_days': (final_date - position['buy_date']).days
                })

        # 최종 결과 계산
        return self.calculate_performance()

    def calculate_performance(self) -> dict:
        """성과 지표 계산"""
        if not self.portfolio_value:
            return {}

        portfolio_df = pd.DataFrame(self.portfolio_value)
        final_value = portfolio_df['total_value'].iloc[-1]

        contributed_capital = self.total_contributed if self.total_contributed > 0 else self.initial_capital
        total_return = (final_value - contributed_capital) / contributed_capital * 100

        # 거래 통계
        trades_df = pd.DataFrame(self.trades) if self.trades else pd.DataFrame()

        if not trades_df.empty:
            win_trades = trades_df[trades_df['profit_pct'] > 0]
            loss_trades = trades_df[trades_df['profit_pct'] < 0]
            win_rate = len(win_trades) / len(trades_df) * 100
            avg_profit = trades_df['profit_pct'].mean()
            avg_win = win_trades['profit_pct'].mean() if len(win_trades) > 0 else 0
            avg_loss = loss_trades['profit_pct'].mean()
            avg_loss = avg_loss if not pd.isna(avg_loss) else 0
            max_profit = trades_df['profit_pct'].max()
            max_loss = trades_df['profit_pct'].min()
            avg_holding_days = trades_df['holding_days'].mean()

            # 손익비 (Profit Factor)
            total_profit = win_trades['profit_amount'].sum() if len(win_trades) > 0 else 0
            total_loss = abs(loss_trades['profit_amount'].sum()) if len(loss_trades) > 0 else 0
            profit_factor = total_profit / total_loss if total_loss > 0 else 0
        else:
            win_rate = 0
            avg_profit = 0
            avg_win = 0
            avg_loss = 0
            max_profit = 0
            max_loss = 0
            avg_holding_days = 0
            profit_factor = 0

        # 일일 수익률 계산 (입금 효과를 뺀 시간 가중 수익률)
        # 계좌 평가액의 단순 변화율을 쓰면 월 납입금이 들어온 날이 수익으로 잡혀
        # 변동성·샤프 비율이 부풀고 최대 낙폭은 작아 보인다.
        daily_returns = _twr_daily_returns(portfolio_df['total_value'], portfolio_df['flow'])
        portfolio_df['daily_return'] = np.nan
        portfolio_df.loc[daily_returns.index, 'daily_return'] = daily_returns.values

        # 연환산 수익률: 납입 시점을 반영한 금액 가중 수익률(IRR)
        # 납입이 처음 한 번뿐이면 일반 CAGR과 같다.
        last_date = portfolio_df['date'].iloc[-1]
        cagr = _xirr(self.cash_flows + [(last_date, final_value)])

        # 변동성 (연율화)
        volatility = daily_returns.std() * np.sqrt(252) * 100 if len(daily_returns) > 0 else 0

        # 샤프 비율 (무위험 수익률 = 0 가정)
        if volatility > 0 and len(daily_returns) > 0:
            avg_daily_return = daily_returns.mean()
            sharpe_ratio = (avg_daily_return / daily_returns.std()) * np.sqrt(252)
        else:
            sharpe_ratio = 0

        # 소티노 비율 (하방 변동성만 고려)
        negative_returns = daily_returns[daily_returns < 0]
        if len(negative_returns) > 0 and len(daily_returns) > 0:
            downside_std = negative_returns.std() * np.sqrt(252)
            avg_daily_return = daily_returns.mean()
            sortino_ratio = (avg_daily_return * 252) / downside_std if downside_std > 0 else 0
        else:
            sortino_ratio = 0

        # Buy & Hold 전략 시뮬레이션 (정확한 계산)
        buy_hold_stats = self.calculate_buy_and_hold()
        buy_hold_return = buy_hold_stats['return_pct']
        buy_hold_final_value = buy_hold_stats['final_value']
        buy_hold_shares = buy_hold_stats['shares']
        buy_hold_mdd = buy_hold_stats['max_drawdown_pct']
        buy_hold_portfolio_values = buy_hold_stats['portfolio_values']
        buy_hold_avg_buy_price = buy_hold_stats['avg_buy_price']
        buy_hold_buy_points = buy_hold_stats['buy_points']
        buy_hold_n_splits = buy_hold_stats['n_splits']
        buy_hold_total_contributed = buy_hold_stats['total_contributed']

        # Buy & Hold 연환산 수익률 (IRR)
        buy_hold_cagr = _xirr(buy_hold_stats['cash_flows'] + [(last_date, buy_hold_final_value)])

        # Buy & Hold 변동성 (입금 효과를 뺀 수익률 기준)
        buy_hold_daily_returns = _twr_daily_returns(buy_hold_portfolio_values, buy_hold_stats['flows'])
        buy_hold_volatility = buy_hold_daily_returns.std() * np.sqrt(252) * 100 if len(buy_hold_daily_returns) > 0 else 0

        # Buy & Hold 샤프 비율
        if buy_hold_volatility > 0 and len(buy_hold_daily_returns) > 0:
            buy_hold_sharpe = (buy_hold_daily_returns.mean() / buy_hold_daily_returns.std()) * np.sqrt(252)
        else:
            buy_hold_sharpe = 0

        # 최대 낙폭 (MDD): 입금 효과를 뺀 수익률 지수 기준
        twr_index = (1 + portfolio_df['daily_return'].fillna(0)).cumprod()
        portfolio_df['cummax'] = twr_index.cummax()
        portfolio_df['drawdown'] = (twr_index - portfolio_df['cummax']) / portfolio_df['cummax'] * 100
        max_drawdown = portfolio_df['drawdown'].min()

        # 칼마 비율 (CAGR / abs(MDD))
        calmar_ratio = cagr / abs(max_drawdown) if max_drawdown < 0 else 0
        buy_hold_calmar = buy_hold_cagr / abs(buy_hold_mdd) if buy_hold_mdd < 0 else 0

        # === Tail Risk 지표 계산 ===
        # VaR (Value at Risk) - 하위 분위수 (손실 기준)
        var_95 = daily_returns.quantile(0.05) * 100 if len(daily_returns) > 0 else 0  # 95% 신뢰수준
        var_99 = daily_returns.quantile(0.01) * 100 if len(daily_returns) > 0 else 0  # 99% 신뢰수준

        # CVaR (Conditional VaR) / ES (Expected Shortfall) - VaR을 초과하는 손실의 평균
        if len(daily_returns) > 0:
            cvar_95 = daily_returns[daily_returns <= daily_returns.quantile(0.05)].mean() * 100
            cvar_99 = daily_returns[daily_returns <= daily_returns.quantile(0.01)].mean() * 100
        else:
            cvar_95 = 0
            cvar_99 = 0

        # Tail Ratio - 상방 잠재력 / 하방 리스크 비율
        if len(daily_returns) > 0:
            upper_tail = daily_returns.quantile(0.95)  # 상위 5%
            lower_tail = daily_returns.quantile(0.05)  # 하위 5%
            tail_ratio = abs(upper_tail / lower_tail) if lower_tail != 0 else 0
        else:
            tail_ratio = 0

        # 최악의 N일 수익률
        worst_days = daily_returns.nsmallest(10) * 100 if len(daily_returns) > 0 else pd.Series([0])
        worst_1day = worst_days.iloc[0] if len(worst_days) > 0 else 0
        worst_5day = worst_days.iloc[:5].mean() if len(worst_days) >= 5 else 0
        worst_10day = worst_days.mean() if len(worst_days) >= 10 else 0

        # Skewness와 Kurtosis (이미 계산되지 않았다면)
        if len(daily_returns) > 0:
            returns_mean = daily_returns.mean()
            returns_std = daily_returns.std()
            skewness = ((daily_returns - returns_mean) / returns_std).pow(3).mean() if returns_std > 0 else 0
            kurtosis = ((daily_returns - returns_mean) / returns_std).pow(4).mean() - 3 if returns_std > 0 else 0
        else:
            skewness = 0
            kurtosis = 0

        # Buy & Hold 총 매수금액 계산
        buy_hold_total_invested = sum([bp['amount'] for bp in buy_hold_buy_points]) if buy_hold_buy_points else 0

        # Buy & Hold 매수/매도 횟수
        buy_hold_buy_count = len(buy_hold_buy_points) if buy_hold_buy_points else 0
        buy_hold_sell_count = len(buy_hold_stats.get('trades', [])) if buy_hold_stats.get('use_risk_mgmt') else 0

        return {
            'initial_capital': self.initial_capital,
            'final_value': final_value,
            'total_return_pct': total_return,
            'total_invested': self.total_invested,  # 총 매수 금액
            'buy_count': self.buy_count,  # 총 매수 횟수
            'sell_count': len(trades_df),  # 총 매도 횟수
            'cagr': cagr,
            'sharpe_ratio': sharpe_ratio,
            'sortino_ratio': sortino_ratio,
            'volatility': volatility,
            'calmar_ratio': calmar_ratio,
            'total_trades': len(trades_df),
            'win_rate': win_rate,
            'profit_factor': profit_factor,
            'avg_profit_pct': avg_profit,
            'avg_win_pct': avg_win,
            'avg_loss_pct': avg_loss,
            'max_profit_pct': max_profit,
            'max_loss_pct': max_loss,
            'avg_holding_days': avg_holding_days,
            'buy_hold_return_pct': buy_hold_return,
            'buy_hold_cagr': buy_hold_cagr,
            'buy_hold_sharpe': buy_hold_sharpe,
            'buy_hold_volatility': buy_hold_volatility,
            'buy_hold_calmar': buy_hold_calmar,
            'buy_hold_total_invested': buy_hold_total_invested,  # Buy & Hold 총 매수 금액
            'buy_hold_buy_count': buy_hold_buy_count,  # Buy & Hold 총 매수 횟수
            'buy_hold_sell_count': buy_hold_sell_count,  # Buy & Hold 총 매도 횟수
            'buy_hold_final_value': buy_hold_final_value,
            'buy_hold_shares': buy_hold_shares,
            'buy_hold_mdd': buy_hold_mdd,
            'buy_hold_portfolio_values': buy_hold_portfolio_values,
            'buy_hold_avg_buy_price': buy_hold_avg_buy_price,
            'buy_hold_buy_points': buy_hold_buy_points,
            'buy_hold_n_splits': buy_hold_n_splits,
            'buy_hold_stats': buy_hold_stats,  # 전체 Buy & Hold 통계 (trades 포함)
            'buy_hold_total_contributed': buy_hold_total_contributed,
            'total_contributed': contributed_capital,
            'max_drawdown_pct': max_drawdown,
            'portfolio_df': portfolio_df,
            'trades_df': trades_df,
            # Tail Risk 지표
            'var_95': var_95,
            'var_99': var_99,
            'cvar_95': cvar_95,
            'cvar_99': cvar_99,
            'tail_ratio': tail_ratio,
            'worst_1day': worst_1day,
            'worst_5day': worst_5day,
            'worst_10day': worst_10day,
            'skewness': skewness,
            'kurtosis': kurtosis
        }

    def calculate_buy_and_hold(self) -> dict:
        """
        Buy & Hold 전략 정확한 계산 (월별 분할 매수 + 선택적 위험 관리)

        전략:
        - n개월 동안 매월 지정된 시점에 분할 매수
          * first: 매월 첫 거래일
          * mid: 매월 중순 (10일~15일 사이)
          * last: 매월 마지막 거래일
        - 고정 금액이 설정되어 있다면 그 금액으로, 아니면 초기 자본을 n등분하여 매수
        - 필요 시 매월 첫 거래일에 추가 납입금 반영
        - 선택적으로 위험 관리 적용 (손절선, 트레일링 스톱, 목표 수익률)
        - 실제 주식 수량 기반 계산

        Returns:
            shares: 총 매수한 주식 수량
            avg_buy_price: 평균 매수 가격
            final_price: 최종 가격
            final_value: 최종 자산 가치
            return_pct: 수익률 (%)
            max_drawdown_pct: 최대 낙폭 (%)
            buy_points: 매수 시점 정보
            trades: 거래 내역 (위험 관리 적용 시)
        """
        n_months = self.buy_hold_splits
        # 월 납입금이 있으면 시작 자본과 모든 납입금을 투자한다 (분할 매수 기간과 무관하게 매월 매수)
        invest_all = self.buy_hold_invest_all_contributions and self.monthly_contribution > 0
        if invest_all:
            n_months = self.data.index.to_period('M').nunique()

        # 매수 시점에 따라 매수일 찾기
        data_with_month = self.data.copy()
        data_with_month['year_month'] = data_with_month.index.to_period('M')

        # 각 월의 매수 거래일 인덱스 찾기
        buy_trading_days = []

        if self.buy_hold_timing == "first":
            # (1) 매월 첫 거래일
            seen_months = set()
            for idx in data_with_month.index:
                year_month = data_with_month.loc[idx, 'year_month']
                if year_month not in seen_months:
                    buy_trading_days.append(idx)
                    seen_months.add(year_month)
                    if len(buy_trading_days) >= n_months:
                        break

        elif self.buy_hold_timing == "mid":
            # (2) 매월 중순 (10일~15일 사이의 거래일)
            month_groups = data_with_month.groupby('year_month')
            for year_month, group in month_groups:
                # 해당 월의 10일~15일 사이 거래일 찾기
                mid_days = group[(group.index.day >= 10) & (group.index.day <= 15)]
                if not mid_days.empty:
                    # 중순 거래일 중 가장 빠른 날
                    buy_trading_days.append(mid_days.index[0])
                else:
                    # 10~15일에 거래일이 없으면 가장 가까운 날 선택
                    closest_idx = np.abs(group.index.day - 12.5).argmin()
                    buy_trading_days.append(group.index[closest_idx])

                if len(buy_trading_days) >= n_months:
                    break

        elif self.buy_hold_timing == "last":
            # (3) 매월 마지막 거래일
            month_groups = data_with_month.groupby('year_month')
            for year_month, group in month_groups:
                # 해당 월의 마지막 거래일
                buy_trading_days.append(group.index[-1])
                if len(buy_trading_days) >= n_months:
                    break

        first_trading_days = buy_trading_days

        # 실제로 매수할 월 수 (데이터가 부족할 수 있음)
        actual_n_months = len(first_trading_days)

        # 포지션 사이징 방식에 따라 월별 매수 금액 결정
        if self.position_sizing_method == "fixed":
            if self.position_size is not None:
                # 고정 금액이 설정된 경우 해당 금액을 그대로 사용
                capital_per_month = self.position_size
            elif actual_n_months > 0:
                # 설정된 고정 금액이 없다면 초기 자본을 균등 분할
                capital_per_month = self.initial_capital / actual_n_months
            else:
                capital_per_month = 0
        else:
            # 동적 방식: 매번 현금의 n%씩 투입 (초기값은 참고용)
            capital_per_month = None

        buy_dates_set = set(first_trading_days)

        # 포트폴리오 상태
        cash_remaining = self.initial_capital
        total_contributed = self.initial_capital
        holdings = []  # [{'buy_price': price, 'shares': shares, 'buy_date': date, 'peak_price': price}]
        portfolio_values = []
        flows = []  # 일별 납입금 (TWR 계산용)
        cash_flows = []  # (날짜, -납입금) — IRR 계산용 (납입은 음수)
        pending_contribution = self.initial_capital  # 아직 투자하지 않은 납입금 (invest_all 모드)
        buy_points = []
        trades = []  # 위험 관리로 인한 거래 기록
        last_contribution_month = None

        # 매일 시뮬레이션
        months_bought = 0
        for i, row in enumerate(self.data.itertuples()):
            idx = row.Index
            current_price = row.Close
            day_flow = self.initial_capital if i == 0 else 0.0

            idx_timestamp = pd.to_datetime(idx, errors='coerce')
            current_month = idx_timestamp.to_period('M') if not pd.isna(idx_timestamp) else None
            if (
                self.monthly_contribution > 0
                and current_month is not None
                and current_month != last_contribution_month
            ):
                cash_remaining += self.monthly_contribution
                total_contributed += self.monthly_contribution
                last_contribution_month = current_month
                day_flow += self.monthly_contribution
                pending_contribution += self.monthly_contribution

            # 매수 시점이면 주식 매수
            if idx in buy_dates_set and months_bought < actual_n_months:
                # 포지션 사이즈 계산
                if invest_all:
                    # 아직 투자하지 않은 납입금 전액 (위험 관리로 판 돈은 재투자하지 않음)
                    buy_amount = min(pending_contribution, cash_remaining)
                    if buy_amount <= 0:
                        buy_amount = None
                elif self.position_sizing_method == "fixed":
                    buy_amount = capital_per_month
                    if buy_amount is not None and cash_remaining < buy_amount:
                        # Buy & Hold는 고정 납입액을 계속 투자해야 하므로
                        # 현금이 부족한 경우 부족분만큼 추가 납입으로 충당한다.
                        shortfall = buy_amount - cash_remaining
                        cash_remaining += shortfall
                        total_contributed += shortfall
                        day_flow += shortfall
                else:
                    if self.monthly_contribution > 0:
                        # 동적 방식이라도 월 납입금은 고정 금액으로 투입한다.
                        buy_amount = self.monthly_contribution
                        if cash_remaining < buy_amount:
                            shortfall = buy_amount - cash_remaining
                            cash_remaining += shortfall
                            total_contributed += shortfall
                            day_flow += shortfall
                    elif self.cash_allocation_pct is not None and self.cash_allocation_pct > 0:
                        # 월 납입금이 없다면 기존 현금 비율 방식 유지
                        buy_amount = cash_remaining * (self.cash_allocation_pct / 100)
                    else:
                        buy_amount = None

                if buy_amount is not None and buy_amount > 0 and cash_remaining >= buy_amount:
                    shares = buy_amount / current_price
                    holdings.append({
                        'buy_price': current_price,
                        'shares': shares,
                        'buy_date': idx,
                        'peak_price': current_price
                    })
                    cash_remaining -= buy_amount
                    months_bought += 1
                    if invest_all:
                        pending_contribution -= buy_amount

                    buy_points.append({
                        'date': idx,
                        'price': current_price,
                        'shares': shares,
                        'amount': buy_amount
                    })

            # 위험 관리 적용 시 매도 조건 체크
            if self.buy_hold_use_risk_mgmt and holdings:
                # 계좌 전체 수익률 기준 목표 수익률 체크 (우선 순위 최상위)
                if self.use_take_profit:
                    holdings_value = sum([h['shares'] * current_price for h in holdings])
                    total_value = cash_remaining + holdings_value
                    base_capital = total_contributed if total_contributed > 0 else self.initial_capital
                    account_profit_pct = (total_value - base_capital) / base_capital

                    # 계좌 전체 수익률이 목표치에 도달하면 모든 포지션 일괄 청산
                    if account_profit_pct >= self.take_profit_pct:
                        for position in holdings:
                            profit_pct = (current_price - position['buy_price']) / position['buy_price']
                            sell_amount = position['shares'] * current_price
                            cash_remaining += sell_amount

                            # 거래 기록
                            trades.append({
                                'buy_date': position['buy_date'],
                                'sell_date': idx,
                                'buy_price': position['buy_price'],
                                'sell_price': current_price,
                                'shares': position['shares'],
                                'profit_pct': profit_pct * 100,
                                'profit_amount': sell_amount - (position['shares'] * position['buy_price']),
                                'sell_reason': f'Take Profit (Account: {account_profit_pct*100:.1f}%)'
                            })

                        # 모든 포지션 청산 완료
                        holdings = []

                # 개별 포지션 매도 조건 체크 (목표 수익률로 전체 청산되지 않은 경우)
                if holdings:
                    new_holdings = []
                    for position in holdings:
                        profit_pct = (current_price - position['buy_price']) / position['buy_price']
                        should_sell = False
                        sell_reason = ''

                        # 최고가 업데이트 (트레일링 스톱용)
                        if current_price > position['peak_price']:
                            position['peak_price'] = current_price

                        # 1. 손절선
                        if self.use_stop_loss and profit_pct <= -self.stop_loss_pct:
                            should_sell = True
                            sell_reason = 'Stop Loss'

                        # 2. 트레일링 스톱
                        elif self.use_trailing_stop:
                            drawdown_from_peak = (current_price - position['peak_price']) / position['peak_price']
                            if drawdown_from_peak <= -self.trailing_stop_pct:
                                should_sell = True
                                sell_reason = 'Trailing Stop'

                        if should_sell:
                            # 매도 실행
                            sell_amount = position['shares'] * current_price
                            cash_remaining += sell_amount

                            # 거래 기록
                            trades.append({
                                'buy_date': position['buy_date'],
                                'sell_date': idx,
                                'buy_price': position['buy_price'],
                                'sell_price': current_price,
                                'shares': position['shares'],
                                'profit_pct': profit_pct * 100,
                                'profit_amount': sell_amount - (position['shares'] * position['buy_price']),
                                'sell_reason': sell_reason
                            })
                        else:
                            new_holdings.append(position)

                    holdings = new_holdings

            # 현재 포트폴리오 가치 = 보유 주식 가치 + 현금
            holdings_value = sum([h['shares'] * current_price for h in holdings])
            current_value = holdings_value + cash_remaining
            portfolio_values.append(current_value)
            flows.append(day_flow)
            if day_flow:
                cash_flows.append((idx, -day_flow))

        # 백테스트 종료 시 보유 중인 모든 포지션 청산 (위험 관리 사용 시 거래 기록)
        if holdings and self.buy_hold_use_risk_mgmt:
            final_date = self.data.index[-1]
            final_price = self.data['Close'].iloc[-1]

            for position in holdings:
                profit_pct = (final_price - position['buy_price']) / position['buy_price']
                sell_amount = position['shares'] * final_price
                cash_remaining += sell_amount

                # 거래 기록
                trades.append({
                    'buy_date': position['buy_date'],
                    'sell_date': final_date,
                    'buy_price': position['buy_price'],
                    'sell_price': final_price,
                    'shares': position['shares'],
                    'profit_pct': profit_pct * 100,
                    'profit_amount': sell_amount - (position['shares'] * position['buy_price']),
                    'sell_reason': 'End of Backtest'
                })

            # 모든 포지션을 현금화했으므로 보유 목록 초기화
            holdings = []

        # 최종 결과 계산
        total_shares = sum([h['shares'] for h in holdings])
        final_value = cash_remaining + sum([h['shares'] * self.data['Close'].iloc[-1] for h in holdings])

        # 평균 매수가 계산
        if buy_points:
            total_invested = sum([bp['amount'] for bp in buy_points])
            total_bought_shares = sum([bp['shares'] for bp in buy_points])
            avg_buy_price = total_invested / total_bought_shares if total_bought_shares > 0 else 0
        else:
            avg_buy_price = 0

        # 수익률
        base_capital = total_contributed if total_contributed > 0 else self.initial_capital
        return_pct = (final_value - base_capital) / base_capital * 100

        # MDD 계산 (입금 효과를 뺀 수익률 기준)
        max_drawdown_pct = _max_drawdown_from_returns(_twr_daily_returns(portfolio_values, flows))

        return {
            'shares': total_shares,
            'avg_buy_price': avg_buy_price,
            'buy_price': self.data['Close'].iloc[0],  # 첫날 가격 (참고용)
            'final_price': self.data['Close'].iloc[-1],
            'final_value': final_value,
            'return_pct': return_pct,
            'max_drawdown_pct': max_drawdown_pct,
            'portfolio_values': portfolio_values,
            'buy_points': buy_points,
            'n_splits': actual_n_months,  # 실제 매수한 월 수
            'trades': trades,
            'use_risk_mgmt': self.buy_hold_use_risk_mgmt,
            'total_contributed': total_contributed,
            'flows': flows,
            'cash_flows': cash_flows
        }
