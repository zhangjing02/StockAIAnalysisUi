import streamlit as st
import sqlite3
import pandas as pd
import importlib
import inspect
import sys
import os
import yfinance as yf
import requests
import numpy as np
import math

from streamlit_lightweight_charts import renderLightweightCharts

from indicators.indicator_base import IndicatorBase
from core.backtest_engine import BacktestEngine


st.set_page_config(layout="wide", page_title="StockAI 量化图表框架")

API_BASE = os.getenv("API_BASE", "https://stockaianalysis.zeabur.app/api/v1")

@st.cache_data
def load_symbols():
    try:
        resp = requests.get(f"{API_BASE}/stocks")
        if resp.status_code == 200:
            stocks = resp.json()
            symbols = [s['symbol'] for s in stocks]
            return symbols if symbols else ["SPY", "AAPL", "MSFT"]
        return ["SPY", "AAPL", "MSFT"]
    except Exception as e:
        return ["SPY", "AAPL", "MSFT"]

@st.cache_data
def get_daily_data(symbol, limit=250):
    try:
        resp = requests.get(f"{API_BASE}/klines", params={"symbol": symbol})
        if resp.status_code != 200:
            return pd.DataFrame()
        
        data = resp.json()
        if isinstance(data, dict) and 'error' in data:
            return pd.DataFrame()
            
        df = pd.DataFrame(data)
        if df.empty or 'date' not in df.columns:
            return pd.DataFrame()
        
        # 统一列名与格式
        df['date'] = pd.to_datetime(df['date'])
        df = df.sort_values(by="date")
        return df[['date', 'open', 'high', 'low', 'close', 'volume']]
    except Exception as e:
        st.error(f"API 请求失败: {e}")
        return pd.DataFrame()

@st.cache_data
def get_local_5m_data(symbol, limit=2000):
    """
    通过 Go 后端 API 获取最新 5m 分时数据
    """
    try:
        resp = requests.get(f"{API_BASE}/intraday", params={"symbol": symbol, "interval": "5m", "limit": limit})
        if resp.status_code != 200:
            return pd.DataFrame()
        
        data = resp.json()
        if isinstance(data, dict) and 'error' in data:
            return pd.DataFrame()
            
        df = pd.DataFrame(data)
        if df.empty or 'time' not in df.columns:
            return pd.DataFrame()
            
        # 统一列名 (Go JSON 中是 time，前端期望 Datetime)
        df.rename(columns={'time': 'Datetime'}, inplace=True)
        df['Datetime'] = pd.to_datetime(df['Datetime'])
        df = df.sort_values(by="Datetime")
        return df[['Datetime', 'open', 'high', 'low', 'close', 'volume']]
    except Exception as e:
        return pd.DataFrame()

@st.cache_data(ttl=60)
def get_intraday_data(symbol, period, interval):
    """
    通过 yfinance 获取分时/5日数据
    """
    try:
        ticker = yf.Ticker(symbol)
        df = ticker.history(period=period, interval=interval)
        if df is None or df.empty:
            return pd.DataFrame()
            
        df = df.reset_index()
        # 统一列名为小写形式
        df.rename(columns={
            'Datetime': 'date', 'Date': 'date',
            'Open': 'open', 'High': 'high', 'Low': 'low', 'Close': 'close', 'Volume': 'volume'
        }, inplace=True)
        
        if 'date' not in df.columns:
             return pd.DataFrame()
             
        # 去除时区信息以便渲染
        if pd.api.types.is_datetime64tz_dtype(df['date']):
            df['date'] = df['date'].dt.tz_localize(None)
            
        return df
    except Exception as e:
        st.error(f"获取分时数据失败: {e}")
        return pd.DataFrame()

def load_all_indicators():
    """
    动态扫描 indicators 目录，加载所有继承 IndicatorBase 的类
    """
    # 强制相对于当前文件目录，避免作为模块被不同目录执行时报错
    base_dir = os.path.abspath(os.path.dirname(__file__))
    indicators_dir = os.path.join(base_dir, "indicators")
    sys.path.insert(0, base_dir)
    
    available_indicators = []
    
    for filename in os.listdir(indicators_dir):
        if filename.endswith(".py") and not filename.startswith("__"):
            module_name = f"indicators.{filename[:-3]}"
            try:
                # 动态导入模块
                mod = importlib.import_module(module_name)
                # 热重载更新 (方便调试)
                importlib.reload(mod)
                
                # 寻找模块中的 IndicatorBase 子类
                for name, obj in inspect.getmembers(mod, inspect.isclass):
                    # 确保不是基类自己，而是它的子类
                    if issubclass(obj, IndicatorBase) and obj is not IndicatorBase:
                        available_indicators.append(obj())
            except Exception as e:
                st.sidebar.error(f"加载插件 {filename} 失败: {str(e)}")
                
    return available_indicators

def sanitize_data(obj):
    """
    递归处理对象，将 float('nan')/inf/NaT 转换为 None (JSON 中的 null)
    并彻底过滤掉会导致 TradingView 崩溃的所有不完整数据点。
    """
    if isinstance(obj, (list, tuple, np.ndarray)):
        res = []
        for i in obj:
            item = sanitize_data(i)
            # --- 核心防御：数据点过滤 ---
            if isinstance(item, dict):
                # 1. 必填：time
                if 'time' in item and item['time'] is None:
                    continue
                # 2. 蜡烛图数据点校验 (必须全有值)
                is_candle = all(k in item for k in ['open', 'high', 'low', 'close'])
                if is_candle and any(item.get(k) is None for k in ['open', 'high', 'low', 'close']):
                    continue
                # 3. 线条/柱状图数据点校验 (必须有值)
                if 'value' in item and item.get('value') is None:
                    # 如果不是蜡烛图(它不带 value 键)，则该点无效
                    if not is_candle:
                        continue
            res.append(item)
        return res
    elif isinstance(obj, dict):
        return {k: sanitize_data(v) for k, v in obj.items()}
    elif isinstance(obj, (float, np.float64, np.float32)):
        if np.isnan(obj) or np.isinf(obj):
            return None
        return float(obj)
    elif isinstance(obj, (int, np.int64, np.int32)):
        return int(obj)
    elif pd.isna(obj):
        return None
    return obj

def main():
    st.title("📈 StockAI 量化图表与动态指标引擎")
    
    timeframes = ["分时", "5日", "日K", "周K", "月K"]
    selected_timeframe = st.radio("图表周期", timeframes, index=2, horizontal=True)
    
    # --- 侧边栏 ---
    st.sidebar.header("控制台")
    
    symbols = load_symbols()
    selected_symbol = st.sidebar.selectbox("选择股票标的", symbols, index=symbols.index('AAPL') if 'AAPL' in symbols else 0)
    days_limit = st.sidebar.slider("初次渲染加载的 K线 数量", 100, 10000, 2000)
    user_main_height = st.sidebar.slider("主图表高度 (像素)", 400, 2000, 800, step=100)
    user_sub_height = st.sidebar.slider("副图表高度 (像素)", 100, 1000, 200, step=50)
    
    if selected_timeframe == "分时":
        # yfinance 最大支持 730d 的 1h 数据，但 1m 只支持 7d, 5m 支持 60d
        df = get_intraday_data(selected_symbol, period="7d", interval="1m")
    elif selected_timeframe == "5日":
        df = get_intraday_data(selected_symbol, period="60d", interval="5m")
    else:
        # 获取日常级别数据 (这里优先请求云端的 get_daily_data, 内部需要配合后端，或者此处前端可以借用 yf 退化)
        # 如果是 yfinance，我们直接要求 max
        df = get_intraday_data(selected_symbol, period="max", interval="1d")
        if df.empty:
            df = get_daily_data(selected_symbol, limit=days_limit)
        if not df.empty:
            df.set_index('date', inplace=True)
            if selected_timeframe == "周K":
                df = df.resample('W-FRI').agg({'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last', 'volume': 'sum'}).dropna()
            elif selected_timeframe == "月K":
                df = df.resample('ME').agg({'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last', 'volume': 'sum'}).dropna()
            df = df.reset_index()
            df = df.tail(days_limit).reset_index(drop=True)

    if df.empty:
        st.warning(f"未能获取 {selected_symbol} 的历史行情数据")
        return
    
    # 强制转换日期并去除 NaT
    df['date'] = pd.to_datetime(df['date'])
    df = df.dropna(subset=['date'])
    
    if df.empty:
        st.warning(f"数据清洗后未发现有效日期点")
        return
        
    # 查询背后隐藏的本地高频 5m 字典
    df_5m = get_local_5m_data(selected_symbol)
        
    st.sidebar.markdown("---")
    st.sidebar.subheader("🔌 指标插件库")
    st.sidebar.write("在 `indicators` 目录放置 Python 代码即可在此处动态显示")
    
    # 获取所有的动态指标
    all_indicators = load_all_indicators()
    active_indicators = []
    
    for indicator in all_indicators:
        is_active = st.sidebar.checkbox(indicator.name, value=False, help=indicator.description)
        if is_active:
            active_indicators.append(indicator)
            
    # --- 指标专属控制台 ---
    if active_indicators:
        st.sidebar.markdown("---")
        st.sidebar.subheader("⚙️ 指标参数调整")
        for indicator in active_indicators:
            with st.sidebar.expander(f"{indicator.name} 设置", expanded=True):
                indicator.render_ui(df)
            
    # --- 计算指标 ---
    # 在计算指标前复制，防止污染原图
    eval_df = df.copy()
    for indicator in active_indicators:
        # 如果指标重写了基于底层 5m 的增强计算接口，则传入 df_5m，否则通过默认 fallback 返回 df
        eval_df = indicator.calculate_with_context(eval_df, df_5m) if hasattr(indicator, 'calculate_with_context') else indicator.calculate(eval_df)

    # === 新增 Tab 布局 ===
    tab_chart, tab_backtest, tab_editor = st.tabs(["📊 图表分析", "🧪 策略回测", "💻 自定义策略编写"])
    
    # === 自定义指标代码模板 ===
    DEFAULT_STRATEGY_TEMPLATE = '''import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from .indicator_base import IndicatorBase

class MyCustomStrategy(IndicatorBase):
    @property
    def name(self) -> str:
        return "我的专属反弹策略"

    @property
    def description(self) -> str:
        return "一个简单的自定义金死叉买卖策略"

    @property
    def is_main_chart(self) -> bool:
        return True # 如果是副图指标（如MACD类），请改为 False

    def render_ui(self, df: pd.DataFrame):
        """在此处为您的指标添加 UI 参数 (将被渲染在侧边栏)"""
        st.write(f"📈 正在分析 {len(df)} 根 K 线")
        # 示例参数，可以通过 self.my_param 保存并在以后使用
        # self.ma_period = st.number_input("均线周期", value=5, step=1)

    def calculate(self, df: pd.DataFrame) -> pd.DataFrame:
        """在此处编写计算逻辑 (直接操作传入的 DataFrame)"""
        if df.empty: return df
        df['custom_MA'] = df['close'].rolling(window=5).mean()
        return df
        
    def plot(self, df: pd.DataFrame, fig: go.Figure, row: int, col: int) -> go.Figure:
        """(旧版接口可选) 在此处绘制额外线条或图形到图表上"""
        return fig

    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        基于您的逻辑生成买卖点用于回测：
        1 为买入 (做多)，-1 为卖出 (平空/开空)，0 为持有/空仓
        """
        if 'signal' not in df.columns:
            df['signal'] = 0
            
        if 'custom_MA' in df.columns:
            # 极简示范：收盘价上穿自编 MA 均线买入，下穿卖出
            prev_close = df['close'].shift(1)
            prev_ma = df['custom_MA'].shift(1)
            
            golden_cross = (prev_close <= prev_ma) & (df['close'] > df['custom_MA'])
            death_cross = (prev_close >= prev_ma) & (df['close'] < df['custom_MA'])
            
            df.loc[golden_cross, 'signal'] = 1
            df.loc[death_cross, 'signal'] = -1
            
        return df
'''
    
    with tab_chart:
        # --- 开始绘图 (TradingView Lightweight Charts) ---
        st.markdown("---")
        
        # 1. 初始化时间映射
        if selected_timeframe in ["分时", "5日"]:
             # 转换为 Unix 时间戳 (秒)
             # 使用 .values.astype('int64') 确保对于各种 Pandas 版本都返回 ns，然后除以 10^9
             time_col = eval_df['date'].values.astype('int64') // 10**9 
        else:
             time_col = eval_df['date'].dt.strftime('%Y-%m-%d')
             
        eval_df['time_mapped'] = time_col
        
        # 2. 准备基础 K线 与 成交量数据
        candle_data = []
        volume_data = []
        
        for _, row in eval_df.iterrows():
            t = row['time_mapped']
            if t is None or pd.isna(t):
                continue
                
            candle_data.append({
                "time": t,
                "open": float(row['open']),
                "high": float(row['high']),
                "low": float(row['low']),
                "close": float(row['close'])
            })
            
            # 绿色上涨，红色下跌
            is_up = row['close'] >= row['open']
            color = "rgba(0, 150, 136, 0.5)" if is_up else "rgba(255, 82, 82, 0.5)"
            volume_data.append({
                "time": t,
                "value": float(row['volume']),
                "color": color
            })
    
        # 动态分配高度
        sub_indicators = [ind for ind in active_indicators if not ind.is_main_chart]
    
        # 3. 构建主图 Chart 配置
        main_chart_options = {
            "height": user_main_height,
            "layout": {
                "background": {"type": "solid", "color": "#ffffff"},
                "textColor": "#191919",
            },
            "grid": {
                "vertLines": {"color": "#e1e1e1"},
                "horzLines": {"color": "#e1e1e1"},
            },
            "crosshair": {
                "mode": 0
            },
            "timeScale": {
                "timeVisible": selected_timeframe in ["分时", "5日"],
                "secondsVisible": False,
            }
        }
    
        # 主图包含的线条系列
        main_series = [
            {
                "type": "Candlestick",
                "data": candle_data,
                "options": {
                    "upColor": "#26a69a",
                    "downColor": "#ef5350",
                    "borderVisible": False,
                    "wickUpColor": "#26a69a",
                    "wickDownColor": "#ef5350"
                }
            },
            {
                "type": "Histogram",
                "data": volume_data,
                "options": {
                    "color": "#26a69a",
                    "priceFormat": {"type": "volume"},
                    "priceScaleId": "", # 空代表 overlay 模式，不抢占 Y 轴
                },
                "priceScale": {
                    "scaleMargins": {"top": 0.85, "bottom": 0}
                }
            }
        ]
    
        # 追加主图指标 (例如均线、缠论标志)
        all_main_markers = []
        for ind in [ind for ind in active_indicators if ind.is_main_chart]:
            if hasattr(ind, 'get_lw_markers'):
                markers_to_add = ind.get_lw_markers(eval_df)
                if markers_to_add:
                    all_main_markers.extend(markers_to_add)
            if hasattr(ind, 'get_lw_series'):
                series_to_add = ind.get_lw_series(eval_df)
                if series_to_add:
                    main_series.extend(series_to_add)
    
        if all_main_markers:
            # 将所有主图 markers 挂载到 K 线系列上 (因为是主图，所以 K 线在索引 0)
            # 预先排序以防 TradingView 报错
            all_main_markers.sort(key=lambda x: x['time'])
            main_series[0]["markers"] = all_main_markers
    
        # 构建统一的 UI 数组
        charts_config = [
            {
                "chart": main_chart_options,
                "series": main_series
            }
        ]
        
        # 4. 构建副图 Chart 配置 (MACD, Squeeze 等)
        sub_indicators = [ind for ind in active_indicators if not ind.is_main_chart]
        
        for ind in sub_indicators:
            if hasattr(ind, 'get_lw_series'):
                sub_series = ind.get_lw_series(eval_df)
                if sub_series:
                    charts_config.append({
                        "chart": {
                            "height": user_sub_height,
                            "layout": {
                                "background": {"type": "solid", "color": "#ffffff"},
                                "textColor": "#191919",
                            },
                            "grid": {
                                "vertLines": {"color": "#e1e1e1"},
                                "horzLines": {"color": "#e1e1e1"},
                            },
                            "timeScale": {
                                "timeVisible": selected_timeframe in ["分时", "5日"],
                            }
                        },
                        "series": sub_series
                    })
    
        # 5. 清理数据 (处理 NaN)
        charts_config = sanitize_data(charts_config)
    
        # 6. 执行渲染！
        # 为解决取消勾选指标导致图表组件不刷新/白屏的问题，我们根据当前选中的指标生成一个动态 key。
        # 这样当指标集变化时，Streamlit 会强制销毁旧组件并创建一个全新的，彻底清除内部残留状态。
        import hashlib
        config_hash = hashlib.md5(str([ind.name for ind in active_indicators]).encode()).hexdigest()[:8]
        chart_key = f"charts_{selected_symbol}_{selected_timeframe}_{config_hash}"
        
        renderLightweightCharts(charts_config, chart_key)

    with tab_backtest:
        st.header("策略回测参数配置")
        col1, col2, col3 = st.columns(3)
        with col1:
            bt_initial_capital = st.number_input("初始资金", min_value=1000.0, value=100000.0, step=10000.0)
            bt_commission = st.number_input("手续费率 (%)", min_value=0.0, max_value=10.0, value=0.1, step=0.01) / 100.0
        with col2:
            bt_direction = st.selectbox("交易方向", ["双向 (多/空)", "仅做多", "仅做空"])
            dir_map = {"双向 (多/空)": "both", "仅做多": "long_only", "仅做空": "short_only"}
            bt_strategy_name = st.selectbox("选择回测策略 (指标)", [ind.name for ind in all_indicators])
        with col3:
            st.info("💡 提示：请在左侧侧边栏勾选并配置该指标的参数。回测将使用侧边栏设定的参数运算。若未勾选，默认使用缺省参数。")
            run_backtest = st.button("🚀 运行回测", use_container_width=True)
            
        if run_backtest:
            # 找到选中的指标实例，这里如果是 active_indicators 里的最好，因为参数已经配置过了
            target_ind = next((ind for ind in active_indicators if ind.name == bt_strategy_name), None)
            if target_ind is None:
                 target_ind = next((ind for ind in all_indicators if ind.name == bt_strategy_name), None)
                 
            # 计算指标
            bt_df = df.copy()
            bt_df = target_ind.calculate_with_context(bt_df, df_5m) if hasattr(target_ind, 'calculate_with_context') else target_ind.calculate(bt_df)
            
            # 生成信号
            if hasattr(target_ind, 'generate_signals'):
                bt_df = target_ind.generate_signals(bt_df)
                
                # 执行回测
                engine = BacktestEngine(
                    initial_capital=bt_initial_capital,
                    commission_rate=bt_commission,
                    direction=dir_map[bt_direction]
                )
                metrics = engine.run(bt_df)
                if 'error' in metrics:
                    st.error(f"回测发生错误: {metrics['error']}")
                else:
                    trade_log = pd.DataFrame(metrics['trades'])
                    
                    # 渲染结果
                    st.subheader("📊 回测结果")
                    m_col1, m_col2, m_col3, m_col4 = st.columns(4)
                    m_col1.metric("累计收益率", f"{metrics['cum_return']*100:.2f}%")
                    m_col2.metric("年化收益率", f"{metrics['cagr']*100:.2f}%")
                    m_col3.metric("最大回撤", f"{metrics['max_drawdown']*100:.2f}%")
                    m_col4.metric("夏普比率", f"{metrics['sharpe_ratio']:.2f}")
                    
                    m2_col1, m2_col2, m2_col3, m2_col4 = st.columns(4)
                    m2_col1.metric("胜率", f"{metrics['win_rate']*100:.2f}%")
                    m2_col2.metric("盈亏比", f"{metrics['profit_factor']:.2f}")
                    m2_col3.metric("最大单笔盈利", f"{metrics['max_profit']*100:.2f}%")
                    m2_col4.metric("总交易次数", f"{metrics['total_trades']}")
                    
                    st.write(f"**📉 最大回撤区间**: {metrics['mdd_start_date']} 至 {metrics['mdd_end_date']}")
                    st.write(f"**📈 最大单笔盈利日期**: {metrics['max_profit_date']}")
                    
                    # 渲染资金曲线与 K 线图（含交易标注）
                    st.subheader("📈 回测可视化分析")
                    
                    # 1. 准备时间映射 (根据 timeframe)
                    if selected_timeframe in ["分时", "5日"]:
                         bt_time_col = bt_df['date'].values.astype('int64') // 10**9 
                    else:
                         bt_time_col = bt_df['date'].dt.strftime('%Y-%m-%d')
                    bt_df['time_mapped'] = bt_time_col
                    
                    # 2. 准备 K 线数据
                    bt_candle_data = []
                    for _, row in bt_df.iterrows():
                        t = row['time_mapped']
                        if t is None or pd.isna(t): continue
                        bt_candle_data.append({
                            "time": t, 
                            "open": float(row['open']), 
                            "high": float(row['high']),
                            "low": float(row['low']), 
                            "close": float(row['close'])
                        })
                    
                    # 3. 准备买卖标注 (Markers)
                    trade_markers = []
                    for _, trade in trade_log.iterrows():
                        # 买入标注
                        t_entry = pd.to_datetime(trade['entry_date'])
                        t_exit = pd.to_datetime(trade['exit_date'])
                        
                        # 查找对应的 time_mapped
                        if selected_timeframe in ["分时", "5日"]:
                            entry_time = int(t_entry.timestamp())
                            exit_time = int(t_exit.timestamp())
                        else:
                            entry_time = t_entry.strftime('%Y-%m-%d')
                            exit_time = t_exit.strftime('%Y-%m-%d')
                        
                        trade_markers.append({
                            "time": entry_time,
                            "position": "belowBar",
                            "color": "#2196F3",
                            "shape": "arrowUp",
                            "text": f"B @ {trade['entry_price']:.2f}"
                        })
                        trade_markers.append({
                            "time": exit_time,
                            "position": "aboveBar",
                            "color": "#e91e63",
                            "shape": "arrowDown",
                            "text": f"S @ {trade['exit_price']:.2f} ({trade['profit_pct']*100:.2f}%)"
                        })
                    
                    trade_markers.sort(key=lambda x: x['time'])
                    
                    # 4. 准备资金曲线数据
                    equity_data = []
                    for _, row in metrics['data'].iterrows():
                        t = pd.to_datetime(row['date'])
                        if selected_timeframe in ["分时", "5日"]:
                            et = int(t.timestamp())
                        else:
                            et = t.strftime('%Y-%m-%d')
                        equity_data.append({"time": et, "value": float(row['equity'])})
                    
                    # 5. 配置图表
                    bt_charts_config = [
                        {
                            "chart": {
                                "height": 450,
                                "layout": {"background": {"type": "solid", "color": "#ffffff"}, "textColor": "#191919"},
                                "grid": {"vertLines": {"color": "#f0f0f0"}, "horzLines": {"color": "#f0f0f0"}},
                                "timeScale": {"timeVisible": selected_timeframe in ["分时", "5日"]}
                            },
                            "series": [
                                {
                                    "type": "Candlestick",
                                    "data": bt_candle_data,
                                    "markers": trade_markers,
                                    "options": {
                                        "upColor": "#26a69a", 
                                        "downColor": "#ef5350",
                                        "borderVisible": False,
                                        "wickUpColor": "#26a69a",
                                        "wickDownColor": "#ef5350"
                                    }
                                }
                            ]
                        },
                        {
                            "chart": {
                                "height": 200,
                                "layout": {"background": {"type": "solid", "color": "#f8f9fa"}, "textColor": "#191919"},
                                "grid": {"vertLines": {"color": "#f0f0f0"}, "horzLines": {"color": "#f0f0f0"}},
                                "timeScale": {"timeVisible": selected_timeframe in ["分时", "5日"]}
                            },
                            "series": [
                                {
                                    "type": "Area",
                                    "data": equity_data,
                                    "options": {
                                        "lineColor": "#2962FF", 
                                        "topColor": "#2962FF", 
                                        "bottomColor": "rgba(41, 98, 255, 0.28)",
                                        "lineWidth": 2
                                    }
                                }
                            ]
                        }
                    ]
                    
                    # 清理并渲染
                    bt_charts_config = sanitize_data(bt_charts_config)
                    renderLightweightCharts(bt_charts_config, f"bt_chart_{selected_symbol}_{bt_strategy_name}_{selected_timeframe}")
                
                if not trade_log.empty:
                    st.subheader("📝 交易记录")
                    st.dataframe(trade_log)
            else:
                st.warning(f"策略 {bt_strategy_name} 暂未实现信号生成逻辑 (generate_signals)，请先在指标脚本中实现该方法。")

    with tab_editor:
        # 这是为了确保 streamlit-ace 正常加载
        try:
            from streamlit_ace import st_ace
            HAS_ACE = True
        except ImportError:
            HAS_ACE = False

        st.header("💻 在线构建与热加载量化策略")
        st.markdown("""
        这里您可以完全基于 Python 自由编写您的独立量化指标和买卖策略。
        编写完成后，点击下方 **保存并热加载**，该指标即可立刻在左侧边栏使用！
        """)

        # 策略基础信息输入
        col1, col2 = st.columns(2)
        with col1:
            strategy_filename = st.text_input("策略文件英文名 (决定存盘位置，如 my_strategy)", value="my_custom_strategy")
        
        st.write("### 📜 Python 代码编辑区")
        
        # 内置代码管理机制，保留用户已编辑代码
        if "custom_code" not in st.session_state:
            st.session_state["custom_code"] = DEFAULT_STRATEGY_TEMPLATE
            
        if HAS_ACE:
            # 引入 Ace 编辑器 (近似 VSCode)
            code_content = st_ace(
                value=st.session_state["custom_code"],
                language="python",
                theme="dracula",
                keybinding="vscode",
                font_size=14,
                tab_size=4,
                wrap=True,
                show_gutter=True,
                auto_update=True,
                height=500
            )
        else:
            code_content = st.text_area("请在这里输入您的策略代码", value=st.session_state["custom_code"], height=500)

        # 语法验证与保存
        if st.button("💾 验证语法并在此项目永久保存", type="primary", use_container_width=True):
            st.session_state["custom_code"] = code_content
            
            # 1. 前置安全与语法校验
            if not strategy_filename.strip() or not strategy_filename.isidentifier():
                st.error("文件名必须是有效的纯英文/数字标识符 (例如: my_macd_2)")
            else:
                try:
                    # 尝试用内置 compile 编译抽象语法树检查明显拼写/缩进错误
                    compile(code_content, f"indicators/{strategy_filename}.py", 'exec')
                    is_valid = True
                except SyntaxError as e:
                    is_valid = False
                    st.error(f"❌ 代码存在 Python 语法错误，拒绝保存！请检查:\n\n错误信息: {e.msg}\n行号: {e.lineno}\n具体代码: {e.text}")
                except Exception as e:
                    is_valid = False
                    st.error(f"❌ 未知验证错误: {e}")

                # 2. 保存写入
                if is_valid:
                    try:
                        import os
                        os.makedirs("indicators", exist_ok=True)
                        file_path = f"indicators/{strategy_filename}.py"
                        with open(file_path, "w", encoding="utf-8") as f:
                            f.write(code_content)
                        st.success(f"✅ 策略已成功保存至 `{file_path}`！正在热重载...")
                        # 触发页面刷新，让 indicators/__init__.py 自动把这个新文件注册为新指标
                        st.rerun()
                    except Exception as e:
                        st.error(f"❌ 存盘失败，可能是权限问题: {e}")

if __name__ == "__main__":
    main()
