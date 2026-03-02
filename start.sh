#!/bin/bash

echo "=========================================="
echo "   StockAI 启动向导 (Mac/Linux版)"
echo "=========================================="
echo ""

if [ ! -d ".venv" ]; then
    echo "[1/3] 正在为您创建 Python 虚拟环境，请稍候..."
    python3 -m venv .venv
else
    echo "[1/3] 虚拟环境已存在，跳过创建。"
fi

echo "[2/3] 正在为您安装/更新必要的依赖库..."
source .venv/bin/activate
pip install -r requirements.txt -q

echo "[3/3] 正在启动 StockAI 界面..."
echo ""
streamlit run app.py
