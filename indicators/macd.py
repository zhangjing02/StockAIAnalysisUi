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
