import pandas as pd
import plotly.graph_objects as go
from .indicator_base import IndicatorBase

class MovingAverage(IndicatorBase):
    @property
    def name(self) -> str:
        return "简单移动平均线 (MA)"

    @property
    def description(self) -> str:
        return "演示指标：计算收盘价的 5日、10日、20日 MA"
        
    @property
    def is_main_chart(self) -> bool:
        return True

    def calculate(self, df: pd.DataFrame) -> pd.DataFrame:
        df['MA5'] = df['close'].rolling(window=5).mean()
        df['MA10'] = df['close'].rolling(window=10).mean()
        df['MA20'] = df['close'].rolling(window=20).mean()
        return df

    def plot(self, df: pd.DataFrame, fig: go.Figure, row: int, col: int) -> go.Figure:
        # 添加 MA5
        fig.add_trace(go.Scatter(
            x=df['date'], y=df['MA5'], 
            mode='lines', name='MA5', 
            line=dict(color='orange', width=1.5)), 
            row=row, col=col
        )
        
        # 添加 MA10
        fig.add_trace(go.Scatter(
            x=df['date'], y=df['MA10'], 
            mode='lines', name='MA10', 
            line=dict(color='blue', width=1.5)), 
            row=row, col=col
        )
        
        # 添加 MA20
        fig.add_trace(go.Scatter(x=df['date'], y=df['MA20'], 
            mode='lines', name='MA20', 
            line=dict(color='purple', width=1.5)), 
            row=row, col=col
        )
        return fig
