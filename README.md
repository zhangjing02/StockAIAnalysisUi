# StockAI 量化图表与动态指标引擎前端

基于 Streamlit 和 TradingView Lightweight Charts 构建的高性能股票量化分析与多指标图表平台。

## 特性
- **动态指标引擎**：支持通过在 `indicators/` 目录下添加 Python 脚本动态热加载量化指标模块。
- **高频数据支持**：自动适配本地后端/云端接口获取最新的 5m 与日 K、周 K、月 K 数据。
- **多图层渲染**：基于 TradingView Lightweight Charts 的交互式主副图表渲染。
- **配置化组件**：直接在侧边栏开关、调节不同量化策略（如 MACD、波动率挤压、均线等）的参数。

## 🔥 快速开始 (小白必看)

为了最快体验本项目，我们为您准备了**一键启动脚本**。您只需要确保电脑上安装了 Python 3.11 或以上版本：

### Windows 用户
双击项目根目录下的 `start.bat` 运行。
或者在命令行中输入：
```bash
start.bat
```

### Mac / Linux 用户
在终端中执行以下命令赋予执行权限并运行：
```bash
chmod +x start.sh
./start.sh
```

*(启动脚本会自动为您创建一个独立的虚拟环境并安装所有相关依赖，最后自动启动应用并在浏览器中打开。)*

---

## 🛠 高级/手动部署部署

如果你希望自己控制环境或者遇到一键脚本报错，可以进行手动安装：

### 1. 环境准备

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

### 3. 配置后端 API (可选)

项目默认连接部署于 Zeabur 上的测试环境接口（`https://stockaianalysis.zeabur.app/api/v1`）。如果需要连接本地后端，可以复制 `.env.example` 为 `.env` 进行设置，或在环境中临时添加：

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
