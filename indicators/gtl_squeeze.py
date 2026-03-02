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

    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        if 'signal' not in df.columns:
            df['signal'] = 0.0

        if 'Momentum' not in df.columns or 'Squeeze_Off' not in df.columns:
            return df
            
        # 寻找 Squeeze Fired (爆发点): 前一根是 On，当前根是 Off
        fired = df['Squeeze_Off'] & (~df['Squeeze_Off'].shift(1).fillna(False))
        
        # 动能为正 -> 做多, 动能为负 -> 做空
        df.loc[fired & (df['Momentum'] > 0), 'signal'] = 1.0
        df.loc[fired & (df['Momentum'] < 0), 'signal'] = -1.0
        
        # Squeeze 策略通常依赖动能衰竭或者回归来平仓。这里一个简单的逻辑：
        # 如果当前持仓且动能开始反身 (柱子变色)，立刻出局。
        # 或者遇到下一个反向 Squeeze Fired 直接反转。为了演示简便，我们只依据 Fired 切入，
        # 并在动量反向越过零轴时强制平仓 (回到 0)
        
        # 先前向填充信号
        df['signal'] = df['signal'].replace(0.0, np.nan).ffill().fillna(0.0)
        
        # 平多仓条件：持有多头 且动量变负
        close_long = (df['signal'] == 1.0) & (df['Momentum'] < 0)
        # 平空仓条件：持有空头 且动量变正
        close_short = (df['signal'] == -1.0) & (df['Momentum'] > 0)
        
        # 强制平仓
        df.loc[close_long | close_short, 'signal'] = 0.0
        
        # 重新填充一次以避免强制平仓后又恢复原先信号
        # 因为上面的 close_long 只是把特定的点置0，为了严谨，更好的方式是：
        # 遍历，维护当前仓位
        
        curr_sig = 0.0
        signals = df['signal'].values
        moms = df['Momentum'].values
        fired_arr = fired.values
        
        for i in range(1, len(df)):
            if fired_arr[i]:
                if moms[i] > 0:
                    curr_sig = 1.0
                elif moms[i] < 0:
                    curr_sig = -1.0
            else:
                 # 检查是否应该平仓
                 if curr_sig == 1.0 and moms[i] < 0:
                     curr_sig = 0.0
                 elif curr_sig == -1.0 and moms[i] > 0:
                     curr_sig = 0.0
                     
            signals[i] = curr_sig
            
        df['signal'] = signals

        return df
