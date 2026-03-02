import pandas as pd
import numpy as np
from typing import Dict, Any, List

class BacktestEngine:
    def __init__(self, initial_capital: float = 100000.0, commission_rate: float = 0.0003, direction: str = 'both'):
        """
        初始化回测引擎
        :param initial_capital: 初始资金
        :param commission_rate: 手续费率（包含滑点等综合成本），例如 万分之三
        :param direction: 交易方向限制，'both' (多空皆做), 'long_only' (只做多), 'short_only' (只做空)
        """
        self.initial_capital = initial_capital
        self.commission_rate = commission_rate
        self.direction = direction

    def run(self, df: pd.DataFrame, signal_col: str = 'signal', price_col: str = 'close') -> Dict[str, Any]:
        """
        执行回测逻辑
        :param df: 包含时序行情数据和交易信号的 DataFrame
        :param signal_col: 交易信号列名，1 为做多，-1 为做空，0 为空仓。
                           注意：这里的 signal 我们定义为目标**持仓状态**，而不是委托单。
                           例如 0 -> 1 代表买入做多， 1 -> 1 代表继续持有， 1 -> 0 代表平仓。
        :param price_col: 结算价格基准（默认收盘价）
        :return: 回测统计结果与详细记录字典
        """
        if df.empty or signal_col not in df.columns or price_col not in df.columns:
             return {"error": "Invalid Data"}
             
        # 复制数据以防污染，对齐按时间升序
        data = df.copy()
        data = data.sort_values(by='date').reset_index(drop=True)
        
        # 应用方向限制
        if self.direction == 'long_only':
            data[signal_col] = data[signal_col].apply(lambda x: x if x > 0 else 0)
        elif self.direction == 'short_only':
            data[signal_col] = data[signal_col].apply(lambda x: x if x < 0 else 0)

        # 核心跟踪变量
        cash = self.initial_capital
        portfolio_value = [cash] * len(data)
        
        current_position = 0.0 # 当前目标持仓单元 (以资金全仓满打满算衡量，这里按 100% 仓位处理为 1, -1)
        entry_price = 0.0
        shares_held = 0.0
        
        trades = [] # 记录每一笔已完成的交易 (平仓时记录)
        
        for i in range(len(data)):
            current_price = data.loc[i, price_col]
            target_pos = data.loc[i, signal_col]
            
            # 判断是否发生持仓状态变更
            if target_pos != current_position:
                # 1. 存在旧仓位，需要先平仓
                if current_position != 0:
                    revenue = shares_held * current_price
                    fee = abs(revenue) * self.commission_rate
                    cash += revenue - fee
                    
                    # 记录一笔完成的交易
                    profit = cash - trades[-1]['entry_cash'] if len(trades) > 0 and trades[-1].get('status') == 'open' else 0
                    if len(trades) > 0 and trades[-1].get('status') == 'open':
                        trades[-1]['exit_idx'] = i
                        trades[-1]['exit_date'] = data.loc[i, 'date']
                        trades[-1]['exit_price'] = current_price
                        trades[-1]['exit_fee'] = fee
                        trades[-1]['profit'] = profit
                        trades[-1]['profit_pct'] = profit / trades[-1]['entry_cash']
                        trades[-1]['status'] = 'closed'

                # 2. 跟进新仓位 (如果有)
                if target_pos != 0:
                    fee = cash * self.commission_rate
                    available_cash = cash - fee
                    shares_held = (available_cash / current_price) if target_pos > 0 else -(available_cash / current_price)
                    cash -= shares_held * current_price
                    
                    trades.append({
                        'type': 'long' if target_pos > 0 else 'short',
                        'entry_idx': i,
                        'entry_date': data.loc[i, 'date'],
                        'entry_price': current_price,
                        'entry_fee': fee,
                        'entry_cash': available_cash, # 用于计算这笔交易的盈亏比
                        'shares': shares_held,
                        'status': 'open' # 标记这是一笔开启的交易
                    })
                else:
                    shares_held = 0
                
                current_position = target_pos
                
            # 更新当前账户总价值 (账面可用现金 + 持仓浮动价值)
            # 若做空，shares_held 为负，current_price 升高则价值减小
            portfolio_value[i] = cash + shares_held * current_price
            
        data['equity'] = portfolio_value
        
        # ====== 绩效指标评估 ======
        summary = self._evaluate_performance(data, trades)
        summary['data'] = data # 携带权益曲线供前端绘图
        summary['trades'] = [t for t in trades if t.get('status') == 'closed']
        
        return summary
        
    def _evaluate_performance(self, data: pd.DataFrame, trades: List[Dict]) -> Dict[str, Any]:
        """
        计算标准回测指标
        """
        init_cap = self.initial_capital
        final_cap = data['equity'].iloc[-1]
        
        # 累计收益率
        cum_return = (final_cap / init_cap) - 1.0

        # 天数计算
        delta_days = (data['date'].iloc[-1] - data['date'].iloc[0]).days
        years = delta_days / 365.25 if delta_days > 0 else 0
        
        # 年化收益率 (CAGR)
        if years > 0 and final_cap > 0:
            cagr = (final_cap / init_cap) ** (1 / years) - 1.0
        else:
            cagr = 0.0

        # 最大回撤 (MDD)
        cum_max = data['equity'].cummax()
        drawdown = (data['equity'] - cum_max) / cum_max
        max_drawdown = drawdown.min()
        
        mdd_end_idx = drawdown.idxmin()
        if pd.isna(mdd_end_idx):
            mdd_start_date = None
            mdd_end_date = None
        else:
            mdd_start_idx = data['equity'].loc[:mdd_end_idx].idxmax()
            mdd_start_date = data.loc[mdd_start_idx, 'date']
            mdd_end_date = data.loc[mdd_end_idx, 'date']

        # 夏普比率 (日度数据简化版，假设无风险利率为 0)
        daily_returns = data['equity'].pct_change().dropna()
        if len(daily_returns) > 0 and daily_returns.std() != 0:
            sharpe_ratio = np.sqrt(252) * (daily_returns.mean() / daily_returns.std())
        else:
            sharpe_ratio = 0.0

        # 交易维度的统计
        closed_trades = [t for t in trades if t.get('status') == 'closed']
        total_trades = len(closed_trades)
        
        if total_trades > 0:
            winning_trades = [t for t in closed_trades if t['profit'] > 0]
            losing_trades = [t for t in closed_trades if t['profit'] < 0]
            
            win_rate = len(winning_trades) / total_trades
            
            gross_profit = sum(t['profit'] for t in winning_trades)
            gross_loss = abs(sum(t['profit'] for t in losing_trades))
            profit_factor = gross_profit / gross_loss if gross_loss > 0 else (999.0 if gross_profit > 0 else 0.0)
            
            max_profit_trade = max(closed_trades, key=lambda x: x['profit']) if winning_trades else None
            max_profit_val = max_profit_trade['profit'] if max_profit_trade else 0.0
            max_profit_date = max_profit_trade['exit_date'] if max_profit_trade else None
        else:
            win_rate = 0.0
            profit_factor = 0.0
            max_profit_val = 0.0
            max_profit_date = None

        return {
            "initial_capital": init_cap,
            "final_capital": final_cap,
            "cum_return": cum_return,
            "cagr": cagr,
            "max_drawdown": max_drawdown,
            "mdd_start_date": mdd_start_date,
            "mdd_end_date": mdd_end_date,
            "sharpe_ratio": sharpe_ratio,
            "total_trades": total_trades,
            "win_rate": win_rate,
            "profit_factor": profit_factor,
            "max_profit": max_profit_val,
            "max_profit_date": max_profit_date
        }
