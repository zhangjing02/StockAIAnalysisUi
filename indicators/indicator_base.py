from abc import ABC, abstractmethod
import pandas as pd
from typing import List, Dict, Any

class IndicatorBase(ABC):
    """
    所有自定义指标的基类。
    """
    @property
    @abstractmethod
    def name(self) -> str:
        """指标的唯一名称，用于UI显示"""
        pass

    @property
    @abstractmethod
    def description(self) -> str:
        """指标描述"""
        pass

    @property
    def is_main_chart(self) -> bool:
        """
        True: 此指标需要叠加在主图 (如K线图) 上 (例如: 均线、缠论中枢)
        False: 此指标需要独立于主图下方绘制 (例如: MACD、KDJ)
        """
        return True

    def render_ui(self, df: pd.DataFrame):
        """
        在这里可以渲染针对该指标特有的 Streamlit UI 组件 (如滑块、参数框)。
        可选实现。
        """
        pass

    @abstractmethod
    def calculate(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        核心数据处理逻辑。
        :param df: 包含至少 'date', 'open', 'high', 'low', 'close', 'volume' 列的 DataFrame。
        :return: 包含计算结果的 DataFrame。如果是主图叠加，建议保留原始 df，横向追加列。
        """
        pass

    def calculate_with_context(self, df: pd.DataFrame, df_5m: pd.DataFrame) -> pd.DataFrame:
        """
        带上下文数据的高级计算逻辑 (默认回退到基础 calculate)。
        允许复杂的指标系统同时看到 "当前的主图 K 线 (df)" 和 "隐藏的微观高频 K 线 (df_5m)"。
        """
        return self.calculate(df)

    @abstractmethod
    def get_lw_series(self, df: pd.DataFrame) -> List[Dict[str, Any]]:
        """
        生成适用于 TradingView Lightweight Charts 的 Series 数据配置序列。
        
        :param df: calculate 方法计算完毕的数据 DataFrame (确保其中的时间轴已被处理为秒级 Timestamp 或严格的 YYYY-MM-DD)
        :return: 包含一个或多个图表 Series 配置的字典列表。
                 例如: 
                 [
                    {
                        "type": "Line", 
        """
        pass

    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        用于回测系统的信号生成接口。
        :param df: 被 calculate 处理后的完整 DataFrame。
        :return: 返回含有 `signal` 目标持仓状态列的新 DataFrame。 (1 为满仓做多，0 为空仓，-1 为做空)
                 如果不实现此方法，默认不参与回测系统，默认全空仓(0)。
        """
        if 'signal' not in df.columns:
            df['signal'] = 0.0
        return df
