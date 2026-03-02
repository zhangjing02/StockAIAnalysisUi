# StockAI 量化图表与动态指标引擎前端

基于 Streamlit 和 TradingView Lightweight Charts 构建的高性能股票量化分析与多指标图表平台。

## 特性
- **动态指标引擎**：支持通过在 `indicators/` 目录下添加 Python 脚本动态热加载量化指标模块。
- **高频数据支持**：自动适配本地后端/云端接口获取最新的 5m 与日 K、周 K、月 K 数据。
- **多图层渲染**：基于 TradingView Lightweight Charts 的交互式主副图表渲染。
- **配置化组件**：直接在侧边栏开关、调节不同量化策略（如 MACD、波动率挤压、均线等）的参数。

## 快速开始

### 1. 环境准备

确保你已经安装了 Python 3.11 或以上版本。推荐使用虚拟环境：

```bash
# 进入项目目录
cd StockAIAnalysisUi

# 创建虚拟环境
python -m venv .venv

# 激活虚拟环境 (Windows)
.venv\Scripts\activate
# 或者 (macOS/Linux)
source .venv/bin/activate
```

### 2. 安装依赖

```bash
pip install -r requirements.txt
```

### 3. 配置环境变量 (可选)

项目默认连接部署在 Zeabur 上的后端 API（`https://stockaianalysis.zeabur.app/api/v1`）。如果需要连接本地运行的后端，可以参考 `.env.example` 进行设置，或者直接在环境中添加：

```bash
# 复制示例文件
cp .env.example .env
```
如果你不用 \'.env\' 文件，可以直接在终端中设置：
```bash
# Windows (PowerShell)
$env:API_BASE="http://127.0.0.1:8080/api/v1"

# macOS/Linux
export API_BASE="http://127.0.0.1:8080/api/v1"
```

### 4. 运行应用

```bash
streamlit run app.py
```

运行后，浏览器会自动打开 `http://localhost:8501`。

## Docker 部署

```bash
# 构建镜像
docker build -t stock-ai-ui .

# 运行容器
docker run -p 8501:8501 -e API_BASE=https://stockaianalysis.zeabur.app/api/v1 stock-ai-ui
```

## 目录结构

- `app.py`: Streamlit 主程序入口
- `indicators/`: 量化指标模块集（继承自 `IndicatorBase` 的子类会自动加载并在 UI 中生效）
- `requirements.txt`: Python 依赖包清单
- `Dockerfile`: 云端/容器化部署配置
- `Procfile`: 传统云服务（如 Heroku）及兼容平台的启动配置文件
