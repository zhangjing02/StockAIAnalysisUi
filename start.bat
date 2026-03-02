@echo off
echo ==========================================
echo    StockAI 启动向导 (Windows版)
echo ==========================================
echo.

if not exist ".venv" (
    echo [1/3] 正在为您创建 Python 虚拟环境，请稍候...
    python -m venv .venv
) else (
    echo [1/3] 虚拟环境已存在，跳过创建。
)

echo [2/3] 正在为您安装/更新必要的依赖库...
call .venv\Scripts\activate
pip install -r requirements.txt -q

echo [3/3] 正在启动 StockAI 界面...
echo.
streamlit run app.py
