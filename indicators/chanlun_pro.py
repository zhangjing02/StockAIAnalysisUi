import pandas as pd
import numpy as np
import plotly.graph_objects as go
from .indicator_base import IndicatorBase
import streamlit as st

class ChanlunPro(IndicatorBase):
    @property
    def name(self) -> str:
        return "缠论Pro (TradingView移植)"

    @property
    def description(self) -> str:
        return "基于用户 Pine Script 移植的增强版无未来函数缠论策略"

    @property
    def is_main_chart(self) -> bool:
        return True

    def render_ui(self, df: pd.DataFrame):
        st.write("✨ **缠论Pro 已启用** (无未来函数)")
        self.k1 = st.slider("成笔最小K线数", 2, 10, 3)
        cols = st.columns(2)
        with cols[0]:
            self.ema_fast_len = int(st.number_input("EMA快", value=60))
            self.vol_ma_len = int(st.number_input("量能MA", value=20))
        with cols[1]:
            self.ema_slow_len = int(st.number_input("EMA慢", value=200))
            self.vol_ratio = float(st.number_input("放量倍数", value=1.2, step=0.1))
            
        st.markdown("---")
        # 预留占位符，等 calculate 跑完得出最新状态后填入表格
        self.ui_placeholder = st.empty()

    def __init__(self):
        # 参数
        self.k1 = 3
        self.ema_fast_len = 60
        self.ema_slow_len = 200
        self.vol_ma_len = 20
        self.vol_ratio = 1.2
        self.rsi_ob = 70
        self.rsi_os = 30
    
    def calculate(self, df: pd.DataFrame) -> pd.DataFrame:
        if len(df) < 200:
            return df

        # 计算基础指标
        df['ma5'] = df['close'].rolling(5).mean()
        df['ema_f'] = df['close'].ewm(span=self.ema_fast_len, adjust=False).mean()
        df['ema_s'] = df['close'].ewm(span=self.ema_slow_len, adjust=False).mean()
        df['vol_ma'] = df['volume'].rolling(self.vol_ma_len).mean()

        # ATR
        high_low = df['high'] - df['low']
        high_close = np.abs(df['high'] - df['close'].shift())
        low_close = np.abs(df['low'] - df['close'].shift())
        ranges = pd.concat([high_low, high_close, low_close], axis=1)
        true_range = np.max(ranges, axis=1)
        df['atr_val'] = true_range.rolling(14).mean()
        df['atr_ma'] = df['atr_val'].rolling(50).mean()

        # RSI
        delta = df['close'].diff()
        up = delta.clip(lower=0)
        down = -1 * delta.clip(upper=0)
        roll_up1 = up.ewm(span=14, adjust=False).mean()
        roll_down1 = down.ewm(span=14, adjust=False).mean()
        rs = roll_up1 / roll_down1
        df['rsi_val'] = 100.0 - (100.0 / (1.0 + rs))

        # MACD
        ema12 = df['close'].ewm(span=12, adjust=False).mean()
        ema26 = df['close'].ewm(span=26, adjust=False).mean()
        df['macd_line'] = ema12 - ema26
        df['signal_line'] = df['macd_line'].ewm(span=9, adjust=False).mean()
        df['hist_line'] = df['macd_line'] - df['signal_line']

        # 初始化状态数组供绘图
        df['fractal_top'] = False
        df['fractal_bottom'] = False
        df['signal_text'] = ""
        df['signal_color'] = ""
        df['is_choppy'] = df['atr_val'] < df['atr_ma'] * 0.8
        
        self.bi_lines = []
        self.xd_lines = []
        self.zs_boxes = []
        self.signals = []

        h = df['high'].values
        l = df['low'].values
        c = df['close'].values
        v = df['volume'].values
        ma5 = df['ma5'].values
        ema_f = df['ema_f'].values
        ema_s = df['ema_s'].values
        vol_ma = df['vol_ma'].values
        macd_line = df['macd_line'].values
        signal_line = df['signal_line'].values
        hist_line = df['hist_line'].values
        rsi_val = df['rsi_val'].values
        
        # 状态变量
        last_top_index = -1
        last_top_price = 0.0
        last_bottom_index = -1
        last_bottom_price = 0.0

        bi_start_price = None
        bi_end_price = None
        bi_start_index = 0
        bi_end_index = 0
        bi_direction = None
        bi_count = 0

        bi_highs = []
        bi_lows = []
        bi_starts = []
        bi_ends = []

        prev_low_price = None
        prev_low_rsi = None
        prev_high_price = None
        prev_high_rsi = None
        
        xd_direction = None
        xd_start_idx = 0
        xd_start_price = 0.0
        
        for i in range(3, len(df)):
            fractal_high_now = h[i-2] > h[i-3] and h[i-2] > h[i-1] and h[i-1] > h[i-3]
            fractal_low_now = l[i-2] < l[i-3] and l[i-2] < l[i-1] and l[i-1] < l[i-3]
            
            i2 = i - 2
            
            trend_up_2 = c[i2] > ema_f[i2] and ema_f[i2] > ema_s[i2]
            trend_down_2 = c[i2] < ema_f[i2] and ema_f[i2] < ema_s[i2]
            vol_surge_2 = v[i2] > vol_ma[i2] * self.vol_ratio
            ma5_up_2 = ma5[i2] > (ma5[i-3] if i-3 >= 0 else ma5[i2])
            ma5_down_2 = ma5[i2] < (ma5[i-3] if i-3 >= 0 else ma5[i2])
            macd_bull_2 = macd_line[i2] > signal_line[i2]
            macd_bear_2 = macd_line[i2] < signal_line[i2]
            macd_hist_rising_2 = hist_line[i2] > (hist_line[i-3] if i-3>=0 else hist_line[i2])
            macd_hist_falling_2 = hist_line[i2] < (hist_line[i-3] if i-3>=0 else hist_line[i2])
            rsi_2 = rsi_val[i2]
            
            rsi_bull_div = False
            rsi_bear_div = False
            
            if fractal_low_now:
                df.at[i2, 'fractal_bottom'] = True
                cur_lp, cur_lr = l[i2], rsi_val[i2]
                if prev_low_price is not None and cur_lp < prev_low_price and cur_lr > prev_low_rsi:
                    rsi_bull_div = True
                prev_low_price, prev_low_rsi = cur_lp, cur_lr
                last_bottom_index = i2
                last_bottom_price = l[i2] # 使用实际价格而非 MA5
                
            if fractal_high_now:
                df.at[i2, 'fractal_top'] = True
                cur_hp, cur_hr = h[i2], rsi_val[i2]
                if prev_high_price is not None and cur_hp > prev_high_price and cur_hr < prev_high_rsi:
                    rsi_bear_div = True
                prev_high_price, prev_high_rsi = cur_hp, cur_hr
                last_top_index = i2
                last_top_price = h[i2] # 使用实际价格而非 MA5
                
            # Up Bi
            if last_bottom_index > 0 and last_top_index > 0 and last_bottom_index < last_top_index:
                k_count = last_top_index - last_bottom_index
                if k_count >= self.k1 and (bi_direction is None or bi_direction == "down"):
                    bi_start_price, bi_end_price = last_bottom_price, last_top_price
                    bi_start_index, bi_end_index = last_bottom_index, last_top_index
                    bi_direction = "up"
                    bi_count += 1
                    bi_highs.append(last_top_price); bi_lows.append(last_bottom_price)
                    bi_starts.append(last_bottom_index); bi_ends.append(last_top_index)
                    self.bi_lines.append((bi_start_index, bi_start_price, bi_end_index, bi_end_price, "blue"))

            # Down Bi
            if last_top_index > 0 and last_bottom_index > 0 and last_top_index < last_bottom_index:
                k_count = last_bottom_index - last_top_index
                if k_count >= self.k1 and (bi_direction is None or bi_direction == "up"):
                    bi_start_price, bi_end_price = last_top_price, last_bottom_price
                    bi_start_index, bi_end_index = last_top_index, last_bottom_index
                    bi_direction = "down"
                    bi_count += 1
                    bi_highs.append(last_top_price); bi_lows.append(last_bottom_price)
                    bi_starts.append(last_top_index); bi_ends.append(last_bottom_index)
                    self.bi_lines.append((bi_start_index, bi_start_price, bi_end_index, bi_end_price, "red"))
                    
            # XianDuan (Line Segments)
            if bi_count >= 2:
                sz = len(bi_starts)
                if sz >= 2:
                    last_bi_h, last_bi_l, last_bi_e = bi_highs[-1], bi_lows[-1], bi_ends[-1]
                    prev_bi_h, prev_bi_l, prev_bi_s = bi_highs[-2], bi_lows[-2], bi_starts[-2]
                    
                    if last_bi_h > last_bi_l and prev_bi_h > prev_bi_l:
                        if xd_direction != "up":
                            xd_direction, xd_start_idx, xd_start_price = "up", prev_bi_s, prev_bi_l
                    if last_bi_h < last_bi_l and prev_bi_h < prev_bi_l:
                        if xd_direction != "down":
                            xd_direction, xd_start_idx, xd_start_price = "down", prev_bi_s, prev_bi_h
                            
                    if xd_direction is not None:
                        # (在 Python 里我们简单存最新的线段对，绘图时全量画出会很多，所以我们精简只画最后的一组或使用增量)
                        # 为了逼真 TradingView current_xd 的行为，我们这里直接记录线段快照
                        self.xd_lines.append((xd_start_idx, xd_start_price, last_bi_e, last_bi_h if xd_direction == "up" else last_bi_l, xd_direction))
            
            # Zhongshu (Centers)
            if bi_count >= 3:
                sz = len(bi_highs)
                h1, h2, h3 = bi_highs[-3], bi_highs[-2], bi_highs[-1]
                l1, l2, l3 = bi_lows[-3], bi_lows[-2], bi_lows[-1]
                s1, e3 = bi_starts[-3], bi_ends[-1]
                zs_top = max(h1, h2, h3)
                zs_bottom = min(l1, l2, l3)
                if zs_bottom < zs_top:
                    self.zs_boxes.append((s1-3, zs_top, e3+3, zs_bottom))
                    
            # Signals: 一买
            lbl_text = ""
            lbl_color = ""
            if fractal_low_now and ma5_up_2:
                score = 1
                if trend_up_2 or not trend_down_2: score += 1
                if vol_surge_2: score += 1
                if rsi_bull_div: score += 1
                if rsi_2 < self.rsi_os + 10: score += 1
                is_counter = trend_down_2
                star_str = "★★★★★" if score >= 5 else "★★★★☆" if score == 4 else "★★★☆☆" if score == 3 else "★★☆☆☆" if score == 2 else "★☆☆☆☆"
                div_str = (" RSI背离" if rsi_bull_div else "") + (" 放量" if vol_surge_2 else "")
                lbl_text = ("⚠一买" if is_counter else "一买") + "\n" + star_str + div_str
                lbl_color = "darkorange" if is_counter else ("red" if score >= 4 else "maroon")
                if not is_counter or rsi_bull_div:
                    self.signals.append((i2, l[i2]*0.985, lbl_text, lbl_color, 'bottom'))
            
            # 简化版其它信号...
            if fractal_low_now and bi_direction == "up" and bi_start_price is not None and l[i2] > bi_start_price:
                score = 1 + (1 if trend_up_2 else 0) + (1 if c[i2]>ema_f[i2] else 0) + (1 if vol_surge_2 else 0) + (1 if macd_bull_2 or macd_hist_rising_2 else 0)
                is_counter = trend_down_2
                self.signals.append((i2, l[i2]*0.985, ("⚠二买\n" if is_counter else "二买\n") + f"Score:{score}", "orange", 'bottom'))

            if fractal_high_now and ma5_down_2:
                score = 1 + (1 if trend_down_2 or not trend_up_2 else 0) + (1 if vol_surge_2 else 0) + (1 if rsi_bear_div else 0) + (1 if rsi_2 > self.rsi_ob-10 else 0)
                is_counter = trend_up_2
                self.signals.append((i2, h[i2]*1.015, ("⚠一卖\n" if is_counter else "一卖\n") + f"Score:{score}", "green", 'top'))

        # 清洗由于逐日记录产生的重复重叠图元
        self.xd_lines = self._dedup_xd(self.xd_lines)
        self.zs_boxes = self._dedup_zs(self.zs_boxes)
        
        # 在侧边栏的占位符中渲染状态表格
        if hasattr(self, 'ui_placeholder'):
            last_row = df.iloc[-1]
            cur_trend_up = last_row['close'] > last_row['ema_f'] > last_row['ema_s']
            cur_trend_down = last_row['close'] < last_row['ema_f'] < last_row['ema_s']
            trend_txt = "🟢 ↑多头" if cur_trend_up else "🔴 ↓空头" if cur_trend_down else "⚪ →震荡"
            
            atr_txt = "🟡 ⚠震荡收缩" if last_row['is_choppy'] else "🟢 ✓趋势扩张"
            
            cur_vol_surge = False if pd.isna(last_row['vol_ma']) else last_row['volume'] > last_row['vol_ma'] * self.vol_ratio
            vol_pct = 0 if pd.isna(last_row['vol_ma']) or last_row['vol_ma'] == 0 else round(last_row['volume'] / last_row['vol_ma'] * 100)
            vol_txt = f"{vol_pct}% {'🟢 ✓放量' if cur_vol_surge else '⚪ 量不足'}"
            
            rsi_v = last_row['rsi_val']
            if pd.isna(rsi_v):
                rsi_txt = "N/A"
            else:
                rsi_state = "🔴 超买" if rsi_v > self.rsi_ob else "🟢 超卖" if rsi_v < self.rsi_os else ""
                rsi_txt = f"{round(rsi_v)} {rsi_state}"
            
            cur_macd_bull = last_row['macd_line'] > last_row['signal_line']
            macd_txt = "🟢 金叉↑" if cur_macd_bull else "🔴 死叉↓"
            if len(df) > 1:
                macd_dyn = " 动能↑" if last_row['hist_line'] > df.iloc[-2]['hist_line'] else " 动能↓"
            else:
                macd_dyn = ""
            macd_txt += macd_dyn

            bi_dir_txt = "🟢 ↑上升" if bi_direction == "up" else "🔴 ↓下降" if bi_direction == "down" else "⚪ 无"
            xd_dir_txt = "🟢 ↑上升" if xd_direction == "up" else "🔴 ↓下降" if xd_direction == "down" else "⚪ 无"

            md_table = f"""
| 缠论 Pro 监控表 | 无未来版 |
| :--- | :--- |
| **笔方向:** | {bi_dir_txt} |
| **笔数量:** | <span style='color:orange'>{bi_count}</span> |
| **线段方向:** | {xd_dir_txt} |
| **EMA趋势:** | {trend_txt} |
| **市场状态:** | {atr_txt} |
| **今日量能:** | {vol_txt} |
| **经典 RSI:** | {rsi_txt} |
| **经典 MACD:**| {macd_txt} |

*⭐ 星号提示：信号出现时，满足共振条件越多星级越高*
"""
            self.ui_placeholder.markdown(md_table, unsafe_allow_html=True)
        
        return df

    def _dedup_xd(self, lines):
        # 简化线段去重：保留以 start_idx 分组的最长的一根
        grouped = {}
        for s_idx, s_price, e_idx, e_price, d in lines:
            if s_idx not in grouped or e_idx > grouped[s_idx][2]:
                grouped[s_idx] = (s_idx, s_price, e_idx, e_price, d)
        return list(grouped.values())
        
    def _dedup_zs(self, boxes):
        grouped = {}
        for s1, z_top, e3, z_bottom in boxes:
            key = (s1, z_top, z_bottom)
            if key not in grouped or e3 > grouped[key][2]:
                grouped[key] = (s1, z_top, e3, z_bottom)
        return list(grouped.values())

    def get_lw_series(self, df: pd.DataFrame) -> list:
        if len(df) == 0:
            return []
            
        if 'time_mapped' not in df.columns:
            if df['date'].dt.time.nunique() > 1:
                 df['time_mapped'] = df['date'].values.astype('int64') // 10**9 
            else:
                 df['time_mapped'] = df['date'].dt.strftime('%Y-%m-%d')
             
        series_list = []
        
        # 1. EMA 快慢线
        ema_f_data = []
        ema_s_data = []
        all_markers = [] # 所有信号点与分型点共用挂载到一个隐形线上或 EMA 上
        
        for i in range(len(df)):
            t = df['time_mapped'].iloc[i]
            if t is None or pd.isna(t):
                continue
            if not pd.isna(df['ema_f'].iloc[i]):
                ema_f_data.append({"time": t, "value": float(df['ema_f'].iloc[i])})
            if not pd.isna(df['ema_s'].iloc[i]):
                ema_s_data.append({"time": t, "value": float(df['ema_s'].iloc[i])})
                
        # 提取完数据后，将 EMA 绘制在主图上
        series_list.append({
            "type": "Line",
            "data": ema_f_data,
            "options": {
                "color": "rgba(100, 150, 255, 0.8)",
                "lineWidth": 1,
            }
        })
        
        series_list.append({
            "type": "Line",
            "data": ema_s_data,
            "options": {
                "color": "rgba(255, 100, 100, 0.8)",
                "lineWidth": 2,
            }
        })
        
        # 4. 缠论 笔 (Bi Lines)
        # 用单条折线连接所有笔的端点
        if self.bi_lines:
            bi_data = []
            # self.bi_lines: (idx1, p1, idx2, p2, c)
            for idx1, p1, idx2, p2, c in self.bi_lines:
                if idx1 in df.index and idx2 in df.index:
                    # 为了构成连续折线
                    t1 = df['time_mapped'].loc[idx1]
                    t2 = df['time_mapped'].loc[idx2]
                    if pd.isna(t1) or pd.isna(t2):
                        continue
                    if len(bi_data) == 0 or bi_data[-1]['time'] != t1:
                        bi_data.append({"time": t1, "value": p1})
                    bi_data.append({"time": t2, "value": p2})
            
            if bi_data:
                series_list.append({
                    "type": "Line",
                    "data": bi_data,
                    "options": {
                        "color": "yellow",
                        "lineWidth": 2,
                        "crosshairMarkerVisible": False
                    }
                })
                
        # 5. 缠论 线段 (XD Lines)
        if self.xd_lines:
            xd_data = []
            for idx1, p1, idx2, p2, d in self.xd_lines:
                if idx1 in df.index and idx2 in df.index:
                    t1 = df['time_mapped'].loc[idx1]
                    t2 = df['time_mapped'].loc[idx2]
                    if pd.isna(t1) or pd.isna(t2):
                        continue
                    if len(xd_data) == 0 or xd_data[-1]['time'] != t1:
                        xd_data.append({"time": t1, "value": p1})
                    xd_data.append({"time": t2, "value": p2})
                    
            if xd_data:
                series_list.append({
                    "type": "Line",
                    "data": xd_data,
                    "options": {
                        "color": "purple",
                        "lineWidth": 3,
                        "lineStyle": 2, # Dashed
                        "crosshairMarkerVisible": False
                    }
                })
                
        # 注：Lightweight Charts 原生不支持在指定价格区间画跨越时间的阴影 Box(用来表示中枢)
        # 因此在 LW Charts 方案中暂时剔除中枢框的渲染，待未来通过横向线段 (priceLine) 或自研插件补全。
        
        return series_list

    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        基于缠论产生的一买、二买及一卖产生信号
        """
        # 0.0 为空仓, 1.0 为做多，-1.0 为做空
        if 'signal' not in df.columns:
            df['signal'] = 0.0
            
        # self.signals: (idx, price, text, color, position)
        buy_indices = [idx for idx, p, txt, c, pos in self.signals if "买" in txt]
        sell_indices = [idx for idx, p, txt, c, pos in self.signals if "卖" in txt]
        
        # 为了兼容 DataFrame 索引
        for idx in buy_indices:
            if idx in df.index:
                 df.loc[idx, 'signal'] = 1.0
                 
        for idx in sell_indices:
             if idx in df.index:
                 df.loc[idx, 'signal'] = -1.0
                 
        # 填充中间状态，持续持有，直到遇到下一个反向信号
        df['signal'] = df['signal'].replace(0.0, np.nan).ffill().fillna(0.0)
        
        return df

    def get_lw_markers(self, df: pd.DataFrame) -> list:
        if len(df) == 0:
            return []
            
        if 'time_mapped' not in df.columns:
            if df['date'].dt.time.nunique() > 1:
                 df['time_mapped'] = df['date'].values.astype('int64') // 10**9 
            else:
                 df['time_mapped'] = df['date'].dt.strftime('%Y-%m-%d')
                 
        all_markers = []
        # 1. 提取分型标记转化为 Markers
        for i in range(len(df)):
            t = df['time_mapped'].iloc[i]
            if t is None or pd.isna(t):
                continue
            if df['fractal_top'].iloc[i]:
                all_markers.append({
                    "time": t, "position": "aboveBar", "color": "red",
                    "shape": "arrowDown", "text": "顶", "size": 1
                })
            elif df['fractal_bottom'].iloc[i]:
                all_markers.append({
                    "time": t, "position": "belowBar", "color": "green",
                    "shape": "arrowUp", "text": "底", "size": 1
                })
                
        # 2. 提取买卖信号转化为 Markers
        for idx, y, txt, color, pos in self.signals:
            if idx in df.index:
                t = df['time_mapped'].loc[idx]
                if pd.isna(t):
                    continue
                clean_txt = txt.replace('\n', ' ')
                all_markers.append({
                    "time": t,
                    "position": "belowBar" if pos == 'bottom' else "aboveBar",
                    "color": color,
                    "shape": "arrowUp" if pos == 'bottom' else "arrowDown",
                    "text": clean_txt,
                    "size": 2
                })
                
        # 强制按时间排序，挂载到 K线的主图上
        all_markers.sort(key=lambda x: x['time'])
        return all_markers
