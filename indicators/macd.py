import pandas as pd
import plotly.graph_objects as go
from .indicator_base import IndicatorBase

class MACD(IndicatorBase):
    @property
    def name(self) -> str:
        return "指数平滑异同移动平均线 (MACD)"

    @property
    def description(self) -> str:
        return "演示副图指标：计算 MACD (12, 26, 9)"
        
    @property
    def is_main_chart(self) -> bool:
        return False # 这是副图指标

    def calculate(self, df: pd.DataFrame) -> pd.DataFrame:
        fast_period = 12
        slow_period = 26
        signal_period = 9

        df['EMA_Fast'] = df['close'].ewm(span=fast_period, adjust=False).mean()
        df['EMA_Slow'] = df['close'].ewm(span=slow_period, adjust=False).mean()
        df['MACD'] = df['EMA_Fast'] - df['EMA_Slow']
        df['MACD_Signal'] = df['MACD'].ewm(span=signal_period, adjust=False).mean()
        df['MACD_Hist'] = df['MACD'] - df['MACD_Signal']
        return df

    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        基于 MACD 快慢线金叉死叉产生回测信号
        """
        if 'MACD' not in df.columns or 'MACD_Signal' not in df.columns:
            df['signal'] = 0.0
            return df
            
        # 1 为金叉买入并持续持有，-1 为死叉卖出并持续做空
        df['signal'] = 0.0
        
        # 寻找金叉和死叉
        bull_cross = (df['MACD'] > df['MACD_Signal']) & (df['MACD'].shift(1) <= df['MACD_Signal'].shift(1))
        bear_cross = (df['MACD'] < df['MACD_Signal']) & (df['MACD'].shift(1) >= df['MACD_Signal'].shift(1))
        
        # 将信号填充到序列中，保持状态直至下一个反向信号
        # 这里为了简化，我们初始填充 1 和 -1，然后用 ffill 填充中间的保持状态
        df.loc[bull_cross, 'signal'] = 1.0
        df.loc[bear_cross, 'signal'] = -1.0
        
        # 0.0 替换为 NaN 以便 ffill，如果开头是 NaN 则补为 0
        df['signal'] = df['signal'].replace(0.0, np.nan).ffill().fillna(0.0)
        
        return df

    def plot(self, df: pd.DataFrame, fig: go.Figure, row: int, col: int) -> go.Figure:
        # MACD 线
        fig.add_trace(go.Scatter(
            x=df['date'], y=df['MACD'], 
            mode='lines', name='MACD', 
            line=dict(color='blue', width=1.5)), 
            row=row, col=col
        )
        # Signal 线
        fig.add_trace(go.Scatter(
            x=df['date'], y=df['MACD_Signal'], 
            mode='lines', name='MACD Signal', 
            line=dict(color='orange', width=1.5)), 
            row=row, col=col
        )
        
        # 柱状图 Histogram, 红色为负, 绿色为正
        colors = ['green' if val >= 0 else 'red' for val in df['MACD_Hist']]
        fig.add_trace(go.Bar(
            x=df['date'], y=df['MACD_Hist'], 
            name='MACD Hist', 
            marker_color=colors), 
            row=row, col=col
        )
        return fig
