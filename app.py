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
    tab_chart, tab_backtest = st.tabs(["📊 图表分析", "🧪 策略回测"])
    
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
                    
                    # 渲染资金曲线图
                    st.subheader("📈 资金曲线")
                    st.area_chart(metrics['data'].set_index('date')['equity'])
                
                if not trade_log.empty:
                    st.subheader("📝 交易记录")
                    st.dataframe(trade_log)
            else:
                st.warning(f"策略 {bt_strategy_name} 暂未实现信号生成逻辑 (generate_signals)，请先在指标脚本中实现该方法。")

if __name__ == "__main__":
    main()
