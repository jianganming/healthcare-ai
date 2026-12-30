# syntax=docker/dockerfile:1
# 仁心医院智慧医疗平台 - 后端服务镜像
# 构建上下文为项目根目录（需要同时访问 backend/ 与 frontend/）。
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app

WORKDIR /app

# 先安装依赖，便于利用 Docker 层缓存：仅代码变更时无需重新安装。
COPY backend/requirements.txt /app/requirements.txt
# 使用清华 PyPI 镜像：国内直连 pypi.org 易超时，导致个别包（如 pydantic）解析失败。
RUN pip install --no-cache-dir -i https://pypi.tuna.tsinghua.edu.cn/simple -r /app/requirements.txt

# 应用代码、前端静态资源与内置知识库（backend/data/knowledge）。
COPY backend /app/backend
COPY frontend /app/frontend

# 上传文档及其向量索引的持久化目录（docker-compose 会挂载命名卷覆盖）。
VOLUME ["/app/backend/data/knowledge_index"]

EXPOSE 8000

# 单进程运行：应用内存中保存会话互斥锁与模型客户端，不宜用多 worker 复制。
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)"
