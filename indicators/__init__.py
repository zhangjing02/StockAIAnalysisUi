from abc import ABC, abstractmethod
import pandas as pd
import plotly.graph_objects as go
from typing import List, Dict, Any, Optional, Tuple

# 导入指标实现类
from .ma import MovingAverage
from .macd import MACD
from .chanlun import Chanlun
from .chanlun_pro import ChanlunPro
from .vp import VolumeProfile
from .gtl_macd import GTL_AgileMACD
from .gtl_squeeze import GTL_VolatilitySqueeze

# 可用指标注册表
AVAILABLE_INDICATORS = {
    "MA (移动平均线)": MovingAverage,
    "MACD (平滑异同移动平均线)": MACD,
    "Agile MACD (敏捷MACD/HMA)": GTL_AgileMACD,
    "Volatility Squeeze (波动挤压)": GTL_VolatilitySqueeze,
    "VAP (筹码分布)": VolumeProfile,
    "缠论中枢/笔/线段 (基础版)": Chanlun,
    "缠论 Pro (1/2/3买卖点)": ChanlunPro,
}

