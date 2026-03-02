import pandas as pd
import plotly.graph_objects as go
from .indicator_base import IndicatorBase

class Chanlun(IndicatorBase):
    @property
    def name(self) -> str:
        return "缠论初级形态 (顶底分型/笔)"

    @property
    def description(self) -> str:
        return "演示指标：识别 K 线简单的顶底分型，并连接成缠论的'笔'"

    @property
    def is_main_chart(self) -> bool:
        return True

    def calculate(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        此处为极简的顶底分型寻找逻辑，未做严格的包含处理，仅供证明
        ‘完全可自编复杂绘图’这套框架的威力。
        """
        df['fractal_top'] = False
        df['fractal_bottom'] = False
        
        # 找顶底 (简单找前后各N根的高低点，N=2)
        n = 2
        for i in range(n, len(df) - n):
            # 顶分型：中间最高，两边低
            is_top = True
            for j in range(1, n + 1):
                if df['high'].iloc[i] <= df['high'].iloc[i-j] or df['high'].iloc[i] <= df['high'].iloc[i+j]:
                    is_top = False
                    break
            if is_top:
                df.at[df.index[i], 'fractal_top'] = True

            # 底分型：中间最低，两边高
            is_bottom = True
            for j in range(1, n + 1):
                if df['low'].iloc[i] >= df['low'].iloc[i-j] or df['low'].iloc[i] >= df['low'].iloc[i+j]:
                    is_bottom = False
                    break
            if is_bottom:
                df.at[df.index[i], 'fractal_bottom'] = True

        return df

    def get_lw_series(self, df: pd.DataFrame) -> list:
        # 提取顶和底的点用于连线
        fractal_points = []
        
        if df['date'].dt.time.nunique() > 1:
             df['time_mapped'] = df['date'].values.astype('int64') // 10**9 
        else:
             df['time_mapped'] = df['date'].dt.strftime('%Y-%m-%d')
        
        for _, row_data in df.iterrows():
            if pd.isna(row_data['time_mapped']):
                continue
            if row_data['fractal_top']:
                fractal_points.append((row_data['time_mapped'], row_data['high'], 'top'))
            elif row_data['fractal_bottom']:
                fractal_points.append((row_data['time_mapped'], row_data['low'], 'bottom'))
                
        # 由于简单的找顶底可能会连续出现多个同方向的分型，我们要过滤一下，保证顶底交替
        filtered_points = []
        last_type = None
        for pt in fractal_points:
            if last_type != pt[2]:
                filtered_points.append(pt)
                last_type = pt[2]
            else:
                # 如果连续两个顶，取更高的
                if pt[2] == 'top' and pt[1] > filtered_points[-1][1]:
                    filtered_points[-1] = pt
                # 如果连续两个底，取更低的
                elif pt[2] == 'bottom' and pt[1] < filtered_points[-1][1]:
                    filtered_points[-1] = pt

        series_list = []
        
        # 绘制“笔” (以线段连接顶和底)
        if filtered_points:
            line_data = []
            markers = []
            
            for pt in filtered_points:
                t, val, f_type = pt
                line_data.append({"time": t, "value": val})
                
                # 标记分型点
                markers.append({
                    "time": t,
                    "position": "aboveBar" if f_type == 'top' else "belowBar",
                    "color": "red" if f_type == 'top' else "green",
                    "shape": "arrowDown" if f_type == 'top' else "arrowUp",
                    "text": "顶" if f_type == 'top' else "底"
                })
            
            # 由于 Lightweight Charts Line Series 默认会用直线连接离散点，所以刚好适合画“笔”
            series_list.append({
                "type": "Line",
                "data": line_data,
                "markers": markers,
                "options": {
                    "color": "yellow",
                    "lineWidth": 2,
                    "crosshairMarkerVisible": False # 线段本身不一定要十字准星
                }
            })
            
        # 注意：LW Charts 标准 API 无法通过内置对象直接画矩形 (中枢)。如果必须画可以通过插件支持。
        # 基础版示例中我们就省去了示范中枢的渲染。
            
        return series_list

    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        根据顶底分型生成交易信号。
        由于确认分型需要向后看 n=2 根 K 线，为了避免回测的未来函数(Look-ahead bias)，
        信号需向后延迟 2 个周期生效。
        """
        if 'signal' not in df.columns:
            df['signal'] = 0
            
        if 'fractal_top' in df.columns and 'fractal_bottom' in df.columns:
            # 延迟2根K线确认信号
            top_signal = df['fractal_top'].shift(2).fillna(False)
            bottom_signal = df['fractal_bottom'].shift(2).fillna(False)
            
            # 底分型买入，顶分型卖出
            df.loc[bottom_signal, 'signal'] = 1
            df.loc[top_signal, 'signal'] = -1
            
        return df
