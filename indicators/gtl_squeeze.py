import pandas as pd
import numpy as np
import plotly.graph_objects as go
from .indicator_base import IndicatorBase

class GTL_VolatilitySqueeze(IndicatorBase):
    """
    GTL 波动率挤压策略 (Volatility Squeeze Breakdown)
    结合布林带 (BB) 和肯特纳通道 (KC)。当 BB 完全收紧在 KC 内部时为 Squeeze On（蓄势期）。
    当 BB 重新扩张突破 KC 时为 Squeeze Fired（爆发期），此时结合动量方向判定多空。
    """
    @property
    def name(self) -> str:
        return "波动挤压策略 (GTL Squeeze)"

    @property
    def description(self) -> str:
        return "布林带与肯特纳通道嵌套，寻找波动率冰点与动能爆发。"

    @property
    def is_main_chart(self) -> bool:
        return False # 副图指标
    def __init__(self, period=20, bb_mult=2.0, kc_mult=1.5):
        super().__init__()
        self.period = period
        self.bb_mult = bb_mult
        self.kc_mult = kc_mult

    def calculate(self, df: pd.DataFrame) -> pd.DataFrame:
        if len(df) < self.period:
            return df
            
        close = df['close']
        high = df['high']
        low = df['low']
        
        # 1. 布林带 (Bollinger Bands) 计算
        sma20 = close.rolling(self.period).mean()
        std20 = close.rolling(self.period).std()
        
        df['BB_Upper'] = sma20 + (std20 * self.bb_mult)
        df['BB_Lower'] = sma20 - (std20 * self.bb_mult)
        
        # 2. 真实波幅 (ATR) 及 肯特纳通道 (Keltner Channels)
        tr1 = high - low
        tr2 = (high - close.shift(1)).abs()
        tr3 = (low - close.shift(1)).abs()
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        
        atr20 = tr.rolling(self.period).mean()
        ema20 = close.ewm(span=self.period, adjust=False).mean()
        
        df['KC_Upper'] = ema20 + (atr20 * self.kc_mult)
        df['KC_Lower'] = ema20 - (atr20 * self.kc_mult)
        
        # 3. 判定 Squeeze 状态 (BB 收紧进 KC 内部)
        df['Squeeze_On'] = (df['BB_Upper'] < df['KC_Upper']) & (df['BB_Lower'] > df['KC_Lower'])
        df['Squeeze_Off'] = ~df['Squeeze_On']
        
        # 4. 动量 (Momentum) 判定爆发方向
        # 线性回归拟合或简单的中心变动值。这里采用: Close 距 中心最高低点平均 的距离的均方根
        highest_high = high.rolling(self.period).max()
        lowest_low = low.rolling(self.period).min()
        center = (highest_high + lowest_low) / 2 + sma20
        var = close - (center / 2)
        
        # 使用快速的 EMA 平滑作为动量表现，替代原本极慢的 np.polyfit rolling apply
        df['Momentum'] = var.ewm(span=self.period, adjust=False).mean()

        return df

    def get_lw_series(self, df: pd.DataFrame) -> list:
        """主框架调用的绘图方法 - 专供 TradingView Lightweight Charts"""
        if 'BB_Upper' not in df.columns or len(df) == 0:
            return []
            
        if df['date'].dt.time.nunique() > 1:
             time_col = df['date'].astype('int64') // 10**9 
        else:
             time_col = df['date'].dt.strftime('%Y-%m-%d')
             
        hist_data = []
        markers = []
        
        mom = df['Momentum'].values
        sqz_on = df['Squeeze_On'].values
        sqz_off = df['Squeeze_Off'].values
        
        for i in range(len(mom)):
            t = df['time_mapped'].iloc[i]
            if t is None or pd.isna(t):
                continue
            
            # 动能柱颜色
            if i == 0 or np.isnan(mom[i]) or np.isnan(mom[i-1]):
                color = "rgba(128, 128, 128, 0.5)"
            elif mom[i] > 0:
                color = "rgba(0, 230, 118, 0.8)" if mom[i] > mom[i-1] else "rgba(105, 240, 174, 0.8)"
            else:
                color = "rgba(255, 82, 82, 0.8)" if mom[i] < mom[i-1] else "rgba(255, 138, 128, 0.8)"
                
            if not np.isnan(mom[i]):
                hist_data.append({"time": t, "value": float(mom[i]), "color": color})
                
            # 挤压状态点阵 (Markers)
            if sqz_on[i]:
                markers.append({
                    "time": t,
                    "position": "inBar",
                    "color": "red",
                    "shape": "circle",
                    "size": 1
                })
            elif sqz_off[i]:
                markers.append({
                    "time": t,
                    "position": "inBar",
                    "color": "green",
                    "shape": "circle",
                    "size": 1
                })

        series_list = []
        
        # 动能柱及标记
        series_list.append({
            "type": "Histogram",
            "data": hist_data,
            "markers": markers, # 将所有的原点附着在动能柱上
            "options": {
                "color": "rgba(0, 230, 118, 0.8)",
                "priceFormat": {"type": "volume"},
                "priceScaleId": "squeeze_scale",
                "scaleMargins": {"top": 0.1, "bottom": 0.1}
            }
        })
        
        return series_list
