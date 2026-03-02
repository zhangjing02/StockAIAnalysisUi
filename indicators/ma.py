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

    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        基于 MA 的金叉死叉生成交易信号
        """
        df['signal'] = 0
        
        # 使用 MA5 和 MA20 均线交叉作为信号
        if 'MA5' in df.columns and 'MA20' in df.columns:
            # 记录上一周期的 MA 状态
            df['prev_ma5'] = df['MA5'].shift(1)
            df['prev_ma20'] = df['MA20'].shift(1)
            
            # 金叉：MA5 上穿 MA20
            golden_cross = (df['prev_ma5'] <= df['prev_ma20']) & (df['MA5'] > df['MA20'])
            # 死叉：MA5 下穿 MA20
            death_cross = (df['prev_ma5'] >= df['prev_ma20']) & (df['MA5'] < df['MA20'])
            
            df.loc[golden_cross, 'signal'] = 1
            df.loc[death_cross, 'signal'] = -1
            
            # 清理辅助列
            df.drop(columns=['prev_ma5', 'prev_ma20'], inplace=True)
            
        return df
