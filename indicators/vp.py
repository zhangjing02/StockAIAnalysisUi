import pandas as pd
import numpy as np
import plotly.graph_objects as go
from .indicator_base import IndicatorBase
import streamlit as st

import streamlit as st
import numpy as np

class VolumeProfile(IndicatorBase):
    @property
    def name(self) -> str:
        return "筹码分布 (Volume Profile - 侧边实体版)"

    @property
    def description(self) -> str:
        return "在最右侧原样还原 TradingView 风格的横向实心筹码柱形分布图"

    @property
    def is_main_chart(self) -> bool:
        return True

    def calculate(self, df: pd.DataFrame) -> pd.DataFrame:
        return self.calculate_with_context(df, pd.DataFrame())

    def calculate_with_context(self, df: pd.DataFrame, df_5m: pd.DataFrame) -> pd.DataFrame:
        if df.empty or 'volume' not in df.columns:
            return df
            
        # 预先找到全局最大最小价格，确定 20 个价格区间
        min_price = df['low'].min()
        max_price = df['high'].max()
        if min_price == max_price:
            return df
            
        bins = np.linspace(min_price, max_price, 21)
        bin_centers = (bins[:-1] + bins[1:]) / 2
        
        # 限制越界
        # 这里重写为更高级的“价格区间平摊”法 (Price-Volume Allocation)
        vol_matrix = np.zeros((len(df), len(bin_centers)))
        curr_profile = np.zeros(len(bin_centers))
        
        lows = df['low'].values
        highs = df['high'].values
        volumes = df['volume'].values
        dates = df['date'].dt.date.values if pd.api.types.is_datetime64_any_dtype(df['date']) else pd.to_datetime(df['date']).dt.date.values
        
        # 预处理 5m 数据以便快速按日期查找
        dict_5m = {}
        if not df_5m.empty:
            df_5m_dates = df_5m['Datetime'].dt.date.values if pd.api.types.is_datetime64_any_dtype(df_5m['Datetime']) else pd.to_datetime(df_5m['Datetime']).dt.date.values
            for r_idx, r_date in enumerate(df_5m_dates):
                if r_date not in dict_5m: dict_5m[r_date] = []
                dict_5m[r_date].append(r_idx)
                
        closes_5m = df_5m['close'].values if not df_5m.empty else []
        vols_5m = df_5m['volume'].values if not df_5m.empty else []
        
        for i in range(len(df)):
            l, h, v = lows[i], highs[i], volumes[i]
            d = dates[i]
            
            if d in dict_5m and len(dict_5m[d]) > 0:
                # 使用真实的高频成交分布
                # 虽然一天的总量可能跟主图日线有细微差别，这里我们用高频总量重新计算
                day_high_freq_vol = 0
                for r_idx in dict_5m[d]:
                    c_5m = closes_5m[r_idx]
                    v_5m = vols_5m[r_idx]
                    bin_idx = np.searchsorted(bins, c_5m) - 1
                    bin_idx = np.clip(bin_idx, 0, len(bin_centers) - 1)
                    curr_profile[bin_idx] += v_5m
                    day_high_freq_vol += v_5m
                    
                # 换手衰减：用当天真实高频总成交量来算衰减率。这里假设标的盘子极大，我们给定一个保守预估 
                # (真实环境应查询数据库中的总股本 shares_outstanding，此处暂用近百日平均成交量的 50 倍作为近似流通盘)
                total_shares_est = volumes.mean() * 50
                turnover = min(day_high_freq_vol / total_shares_est, 1.0)
                curr_profile = curr_profile * (1 - turnover)
            else:    
                # 如果当天涨跌停一条线，或者极度缩量 (退化回均摊算法)
                if h == l:
                    idx = np.searchsorted(bins, l) - 1
                    idx = np.clip(idx, 0, len(bin_centers) - 1)
                    curr_profile[idx] += v
                else:
                    # 找到当天价格区间跨越了哪几个 bin
                    start_idx = np.searchsorted(bins, l) - 1
                    end_idx = np.searchsorted(bins, h) - 1
                    
                    start_idx = np.clip(start_idx, 0, len(bin_centers) - 1)
                    end_idx = np.clip(end_idx, 0, len(bin_centers) - 1)
                    
                    if start_idx == end_idx:
                        curr_profile[start_idx] += v
                    else:
                        # 将这一天的成交量均匀散布到跨过的每一个价格格子里
                        span = end_idx - start_idx + 1
                        avg_v = v / span
                        for b in range(start_idx, end_idx + 1):
                            curr_profile[b] += avg_v
                            
                # 换手衰减：如果连 5m 都没有，按当日粗糙总量扣减历史
                total_shares_est = volumes.mean() * 50
                turnover = min(v / total_shares_est, 1.0)
                curr_profile = curr_profile * (1 - turnover)
                # 如果当天涨跌停一条线，或者极度缩量 (退化回均摊算法)
                if h == l:
                    idx = np.searchsorted(bins, l) - 1
                    idx = np.clip(idx, 0, len(bin_centers) - 1)
                    curr_profile[idx] += v
                else:
                    # 找到当天价格区间跨越了哪几个 bin
                    start_idx = np.searchsorted(bins, l) - 1
                    end_idx = np.searchsorted(bins, h) - 1
                    
                    start_idx = np.clip(start_idx, 0, len(bin_centers) - 1)
                    end_idx = np.clip(end_idx, 0, len(bin_centers) - 1)
                    
                    if start_idx == end_idx:
                        curr_profile[start_idx] += v
                    else:
                        # 将这一天的成交量均匀散布到跨过的每一个价格格子里
                        span = end_idx - start_idx + 1
                        avg_v = v / span
                        for b in range(start_idx, end_idx + 1):
                            curr_profile[b] += avg_v
                            
            # [致命 Bug 修复处]：在此处必须记录下历史截止该天的截面筹码快照！
            # 这是供悬停时查找任意一天特定截面的唯一数据源
            vol_matrix[i, :] = curr_profile.copy()
            
        # 彻底还原为最初版本的：鼠标悬停 K 线时才展示的字符微缩版筹码图
        hover_texts = []
        for i in range(len(df)):
            profile = vol_matrix[i]
            max_p_vol = profile.max()
            poc_idx = profile.argmax()
            
            # 构建微缩视图 (将 20 个 bin 用 ASCII 精简显示)
            html_parts = ["<br><b>📊 历史筹码堆叠:</b><br>"]
            
            # 从高价往下画
            for b in range(len(bin_centers)-1, -1, -1):
                vol_amt = profile[b]
                if vol_amt <= 0 and max_p_vol > 0:
                    continue # 忽略全空的价位以节省屏幕
                    
                price_label = f"{bin_centers[b]:.1f}"
                
                # 画长度（最高 15 格的纯 ASCII 方块）
                bar_len = int((vol_amt / max_p_vol) * 15) if max_p_vol > 0 else 0
                bar_str = "█" * bar_len
                
                # 标记 POC
                if b == poc_idx and vol_amt > 0:
                    bar_str += " (POC)"
                
                # 对齐
                html_parts.append(f"{price_label.rjust(7)} | {bar_str}")
                
            hover_text = "<br>".join(html_parts)
            hover_texts.append(hover_text)
            
        df['vp_hover'] = hover_texts
        return df

    def plot(self, df: pd.DataFrame, fig: go.Figure, row: int, col: int) -> go.Figure:
        # 这个指标比较特殊，它是修改主图 K 线的 Hover，或者是叠加一个不可见的 Scatter 捕捉 Hover
        if 'vp_hover' in df.columns:
            # 叠加一层完全透明的大散点，只留作触发 Hover 用
            fig.add_trace(go.Scatter(
                x=df['date'], y=df['close'],
                mode='markers',
                marker=dict(size=10, opacity=0, color='blue'), # 完全透明
                hoverinfo="text",
                hovertext=df['vp_hover'],
                name='历史筹码浏览区'
            ), row=row, col=col)
            
        return fig

    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        筹码分布本身主要用于支撑阻力参考，较少直接作为买卖点信号。
        这里默认返回无操作信号（0）。如果有特定交易策略，也可以在此拓展（如价格突破密集区等）。
        """
        if 'signal' not in df.columns:
            df['signal'] = 0
        return df

