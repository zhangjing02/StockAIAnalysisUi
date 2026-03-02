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
    for ind in [ind for ind in active_indicators if ind.is_main_chart]:
        if hasattr(ind, 'get_lw_series'):
            series_to_add = ind.get_lw_series(eval_df)
            if series_to_add:
                main_series.extend(series_to_add)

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

if __name__ == "__main__":
    main()
