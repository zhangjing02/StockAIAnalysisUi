import pandas as pd
import numpy as np
import streamlit as st
import plotly.graph_objects as go
from .indicator_base import IndicatorBase

class GTLTriLineScalping(IndicatorBase):
    @property
    def name(self) -> str:
        return "GTL 三线剥头皮策略"
        
    @property
    def description(self) -> str:
        return "源自 GTL Quant Strategy：结合 ADX 过滤、Stochastic 动量线（紫线）及布林带变体构成的顶（红）/底（绿）轨道，适合高波动宽幅震荡市场的短线博弈。"
    
    def __init__(self):
        super().__init__()
        # ADX 过滤参数
        self.adx_period = 14
        self.adx_threshold = 25
        # Stochastic 动量参数
        self.stoch_k_period = 14
        self.stoch_d_period = 3
        # 包络线(轨道)参数
        self.env_period = 20
        self.env_multiplier = 2.0
    
    def render_ui(self, df: pd.DataFrame):
        st.info(
            "📈 **策略说明与图表解读：**\n\n"
            "- **图表显示**：主图会叠加三根线。**🔴 上轨 (阻力线)**：作为价格强压区。**🟢 下轨 (支撑线)**：作为价格低吸区。**🟣 动量线 (紫线)**：反映短期动能。\n"
            "- **做多条件 (一买)**：紫线向下触及或跌破绿线后发生拐头向上，且此时 **ADX** 超过设定阈值（确认有波动支撑）。\n"
            "- **平仓/做空条件 (一卖)**：紫线向上触及或突破红线后发生拐头向下。\n"
            "该策略已内置信号生成逻辑，您可以在 **策略回测** 面板中选择本策略进行回测，胜率和收益表现会受到当前参数的影响。"
        )
        
        cols = st.columns(4)
        with cols[0]:
            self.adx_period = st.number_input("ADX 周期", value=self.adx_period, step=1, key="tri_adx_p")
        with cols[1]:
            self.adx_threshold = st.number_input("ADX 过滤阈值", value=self.adx_threshold, step=1, key="tri_adx_t")
        with cols[2]:
            self.stoch_k_period = st.number_input("动量周期(紫线)", value=self.stoch_k_period, step=1, key="tri_stk_p")
        with cols[3]:
            self.env_period = st.number_input("轨道周期(红绿线)", value=self.env_period, step=1, key="tri_env_p")
            
    def _calculate_adx(self, df):
        # 计算 TR (True Range)
        high = df['high']
        low = df['low']
        close = df['close']
        
        tr1 = high - low
        tr2 = (high - close.shift(1)).abs()
        tr3 = (low - close.shift(1)).abs()
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        
        # 计算 DM
        up_move = high - high.shift(1)
        down_move = low.shift(1) - low
        
        plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
        minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)
        
        # 平滑
        tr_smooth = tr.rolling(window=self.adx_period).sum()
        plus_di = 100 * (pd.Series(plus_dm).rolling(window=self.adx_period).sum() / tr_smooth)
        minus_di = 100 * (pd.Series(minus_dm).rolling(window=self.adx_period).sum() / tr_smooth)
        
        dx = 100 * (abs(plus_di - minus_di) / (plus_di + minus_di))
        adx = dx.rolling(window=self.adx_period).mean()
        
        return adx, plus_di, minus_di
        
    def _calculate_stochastic(self, df):
        lowest_low = df['low'].rolling(window=self.stoch_k_period).min()
        highest_high = df['high'].rolling(window=self.stoch_k_period).max()
        
        # 归一化到类似价格区域的相对位置以便于画在同一图或者单独副图。
        # 这里为了视觉上的“碰撞”，我们把它映射回价格区间：动量紫线 = 最低价 + %K * (最高价-最低价)
        stoch_k = (df['close'] - lowest_low) / (highest_high - lowest_low)
        # 紫线直接映射到价格区间以实现碰撞
        purple_line = lowest_low + stoch_k * (highest_high - lowest_low)
        # 做一下简单的 D 平滑作为实际操作紫线
        purple_line_smoothed = purple_line.rolling(window=self.stoch_d_period).mean()
        return purple_line_smoothed

    def _calculate_envelopes(self, df):
        # 替代简单的布林带为底/顶包络线
        basis = df['close'].rolling(window=self.env_period).mean()
        dev = df['close'].rolling(window=self.env_period).std() * self.env_multiplier
        top_resistance = basis + dev # 红线
        bottom_support = basis - dev # 绿线
        return top_resistance, bottom_support

    def calculate(self, df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        
        # 1. 计算 ADX (用于趋势过滤)
        df['ADX'], _, _ = self._calculate_adx(df)
        
        # 2. 计算动量线 (紫线) - 映射到了主图价格带
        df['Purple_Line'] = self._calculate_stochastic(df)
        
        # 3. 计算阻力支撑 (红绿线)
        df['Red_Resistance'], df['Green_Support'] = self._calculate_envelopes(df)
        
        return df

    def get_lw_series(self, df: pd.DataFrame) -> list:
        # 主图叠加红、绿、紫三线 (由于已经映射到价格带，可直接叠加)
        series_list = []

        if 'time_mapped' not in df.columns:
            if df['date'].dt.time.nunique() > 1:
                 df['time_mapped'] = df['date'].astype('int64') // 10**9 
            else:
                 df['time_mapped'] = df['date'].dt.strftime('%Y-%m-%d')
        
        # 绿线 (支撑)
        series_list.append({
            "type": "Line",
            "name": "Tri-Line 下轨(绿)",
            "data": df[['time_mapped', 'Green_Support']].rename(columns={'time_mapped': 'time', 'Green_Support': 'value'}).dropna().to_dict('records'),
            "options": {
                "color": "rgba(0, 255, 0, 0.6)",
                "lineWidth": 1.5,
                "priceLineVisible": False
            }
        })
        
        # 红线 (阻力)
        series_list.append({
            "type": "Line",
            "name": "Tri-Line 上轨(红)",
            "data": df[['time_mapped', 'Red_Resistance']].rename(columns={'time_mapped': 'time', 'Red_Resistance': 'value'}).dropna().to_dict('records'),
            "options": {
                "color": "rgba(255, 0, 0, 0.6)",
                "lineWidth": 1.5,
                "priceLineVisible": False
            }
        })
        
        # 紫线 (动量)
        series_list.append({
            "type": "Line",
            "name": "Tri-Line 动量(紫)",
            "data": df[['time_mapped', 'Purple_Line']].rename(columns={'time_mapped': 'time', 'Purple_Line': 'value'}).dropna().to_dict('records'),
            "options": {
                "color": "rgba(255, 0, 255, 0.9)",
                "lineWidth": 2,
                "priceLineVisible": False
            }
        })
        
        return series_list

    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        生成回测买卖信号。
        买入规则：紫线(动量线)从下方上穿绿线(支撑位)，表明获得了支撑并开始反弹。且此时 ADX > 设定阈值。
        卖出规则：紫线从上方下穿红线(阻力位)，表明受阻回落。
        """
        if 'Purple_Line' not in df.columns:
            df = self.calculate(df)
            
        signals = pd.Series(0, index=df.index)
        
        # 1. 计算 ADX 过滤 (只要高于阈值即可，不苛求必须严格持续上升，增加灵活性)
        adx_valid = df['ADX'] > self.adx_threshold
        
        # 2. 上穿绿线 (买入条件)
        # 当前 Purple Line 大于绿线，且前一根小于等于绿线
        cross_up_green = (df['Purple_Line'] > df['Green_Support']) & (df['Purple_Line'].shift(1) <= df['Green_Support'].shift(1))
        buy_condition = cross_up_green & adx_valid
        
        # 3. 下穿红线 (卖出条件)
        # 当前 Purple Line 小于红线，且前一根大于等于红线
        cross_down_red = (df['Purple_Line'] < df['Red_Resistance']) & (df['Purple_Line'].shift(1) >= df['Red_Resistance'].shift(1))
        sell_condition = cross_down_red
        
        signals[buy_condition] = 1
        signals[sell_condition] = -1
        
        df['signal'] = signals
        return df
