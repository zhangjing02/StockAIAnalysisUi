import pandas as pd
import numpy as np
from .indicator_base import IndicatorBase

class GTL_AgileMACD(IndicatorBase):
    """
    GTL Agile MACD (敏捷型 MACD)
    基于 Hull Moving Average (HMA) 替代传统的 EMA，以减少滞后性，提前捕捉趋势反转。
    """
    @property
    def name(self) -> str:
        return "敏捷型 MACD (GTL Agile)"

    @property
    def description(self) -> str:
        return "基于 Hull Moving Average (HMA) 替代 EMA，消除滞后性，提前预警。"

    @property
    def is_main_chart(self) -> bool:
        return False # 副图指标
    def __init__(self, fast_period=12, slow_period=26, signal_period=9):
        super().__init__()
        self.fast_period = fast_period
        self.slow_period = slow_period
        self.signal_period = signal_period

    def _wma(self, series: pd.Series, period: int) -> pd.Series:
        """计算加权移动平均线 (Weighted Moving Average)"""
        weights = np.arange(1, period + 1)
        return series.rolling(period).apply(lambda prices: np.dot(prices, weights) / weights.sum(), raw=True)

    def _hma(self, series: pd.Series, period: int) -> pd.Series:
        """
        计算赫尔移动平均线 (Hull Moving Average)
        HMA = WMA(2 * WMA(n/2) - WMA(n), sqrt(n))
        """
        half_length = int(period / 2)
        sqrt_length = int(np.sqrt(period))
        
        # 2 * WMA(n/2) - WMA(n)
        wmaf = self._wma(series, half_length)
        wmas = self._wma(series, period)
        diff = 2 * wmaf - wmas
        
        # WMA(diff, sqrt(n))
        return self._wma(diff, sqrt_length)

    def calculate(self, df: pd.DataFrame) -> pd.DataFrame:
        if len(df) < self.slow_period:
            return df
            
        close = df['close']
        
        # 1. Fast & Slow HMA
        fast_hma = self._hma(close, self.fast_period)
        slow_hma = self._hma(close, self.slow_period)
        
        # 2. DIF
        dif = fast_hma - slow_hma
        
        # 3. DEA (Signal Line)，基于 DIF 的 HMA
        dea = self._hma(dif, self.signal_period)
        
        # 4. MACD Histogram
        macd_hist = dif - dea
        
        df['Agile_MACD_DIF'] = dif
        df['Agile_MACD_DEA'] = dea
        df['Agile_MACD_Hist'] = macd_hist
        
        return df

    def get_lw_series(self, df: pd.DataFrame) -> list:
        """主框架调用的绘图方法 - 专供 TradingView Lightweight Charts"""
        if 'Agile_MACD_DIF' not in df.columns or len(df) == 0:
            return []
            
        # 根据是否有时分秒，转化为 timestamp 或 YYYY-MM-DD 字符串交由 LW Charts 处理
        # LW Charts 要求带有时间的格式最好是 unix 时间戳或者严格的 YYYY-MM-DD 字符
        if df['date'].dt.time.nunique() > 1:
             # 如果是带时分的，使用 Unix Timestamp
             time_col = df['date'].astype('int64') // 10**9 
        else:
             time_col = df['date'].dt.strftime('%Y-%m-%d')
             
        dif_data = []
        dea_data = []
        hist_data = []
        
        hist = df['Agile_MACD_Hist'].values
        dif_vals = df['Agile_MACD_DIF'].values
        dea_vals = df['Agile_MACD_DEA'].values
        t_vals = time_col.values
        
        for i in range(len(df)):
            t = df['time_mapped'].iloc[i]
            if t is None or pd.isna(t):
                continue
            if not np.isnan(dif_vals[i]):
                dif_data.append({"time": t, "value": float(dif_vals[i])})
            if not np.isnan(dea_vals[i]):
                dea_data.append({"time": t, "value": float(dea_vals[i])})
                
            if i == 0 or np.isnan(hist[i]) or np.isnan(hist[i-1]):
                color = "rgba(128, 128, 128, 0.5)"
            elif hist[i] >= 0:
                color = "rgba(38, 166, 154, 0.8)" if hist[i] > hist[i-1] else "rgba(178, 223, 219, 0.8)" 
            else:
                color = "rgba(239, 83, 80, 0.8)" if hist[i] < hist[i-1] else "rgba(255, 205, 210, 0.8)"
                
            if not np.isnan(hist[i]):
                hist_data.append({"time": t, "value": float(hist[i]), "color": color})

        series_list = []
        
        # MACD Hist (Histogram)
        series_list.append({
            "type": "Histogram",
            "data": hist_data,
            "options": {
                "color": "rgba(38, 166, 154, 0.8)",
                "priceFormat": {"type": "volume"},
                "priceScaleId": "macdh", # 可以分配独立的 scale 让柱子在中心
                "scaleMargins": {"top": 0.3, "bottom": 0}
            }
        })
        
        # DIF Line
        series_list.append({
            "type": "Line",
            "data": dif_data,
            "options": {
                "color": "#2962FF",
                "lineWidth": 2,
                "priceScaleId": "macd_line"
            }
        })
        
        # DEA Line
        series_list.append({
            "type": "Line",
            "data": dea_data,
            "options": {
                "color": "#FF6D00",
                "lineWidth": 2,
                "priceScaleId": "macd_line"
            }
        })
        
        return series_list

    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        if 'signal' not in df.columns:
            df['signal'] = 0.0
            
        if 'Agile_MACD_DIF' not in df.columns or 'Agile_MACD_DEA' not in df.columns:
            return df

        # 金叉做多
        buy_sig = (df['Agile_MACD_DIF'] > df['Agile_MACD_DEA']) & (df['Agile_MACD_DIF'].shift(1).fillna(0) <= df['Agile_MACD_DEA'].shift(1).fillna(0))
        # 死叉做空
        sell_sig = (df['Agile_MACD_DIF'] < df['Agile_MACD_DEA']) & (df['Agile_MACD_DIF'].shift(1).fillna(0) >= df['Agile_MACD_DEA'].shift(1).fillna(0))

        df.loc[buy_sig, 'signal'] = 1.0
        df.loc[sell_sig, 'signal'] = -1.0
        
        # 填充信号状态，持有期间保持 1 或 -1
        df['signal'] = df['signal'].replace(0.0, np.nan).ffill().fillna(0.0)

        return df
