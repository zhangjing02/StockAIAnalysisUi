# 使用极简的 Python Alpine 镜像 (约 50MB) 作为基础
FROM python:3.11-alpine

# 设置工作目录
WORKDIR /app

# 安装必要的编译依赖 (因为 pandas/scipy 需要 C 编译环境，安装完后清理以减小镜像体积)
RUN apk add --no-cache build-base linux-headers \
    && pip install --no-cache-dir --upgrade pip

# 首先只拷贝 requirements.txt，利用 Docker 构建缓存层加速依赖安装
COPY requirements.txt .

# 安装 Streamlit 及其依赖 (不使用缓存以保持镜像干瘪)
RUN pip install --no-cache-dir -r requirements.txt \
    && apk del build-base linux-headers

# 拷贝前端的全部源代码
COPY . .

# 暴露 Streamlit 指定的 8501 端口
EXPOSE 8501

# 设置环境变量，确保 Python 输出且不使用缓冲
ENV PYTHONUNBUFFERED=1

# 启动命令
CMD ["streamlit", "run", "app.py", "--server.port", "8501", "--server.address", "0.0.0.0"]
