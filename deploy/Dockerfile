# 多阶段构建：镜像里不带构建期依赖，也不带 root
FROM python:3.12-slim AS build
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.12-slim
LABEL org.opencontainers.image.title="ops-workbench" \
      org.opencontainers.image.description="运营数据工作台 · 只读数据服务" \
      org.opencontainers.image.source="https://github.com/19X19BTR/ops-workbench"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    WORKBENCH_HOST=0.0.0.0 \
    WORKBENCH_PORT=8765 \
    WORKBENCH_AUDIT_DIR=/data/logs

COPY --from=build /install /usr/local
WORKDIR /app
COPY server.py datasource_sql.py pipeline.py ./
COPY workbench/ ./workbench/
COPY config/config.example.json ./config/config.example.json
COPY bin/ ./bin/

RUN useradd --system --uid 10001 --create-home workbench \
    && mkdir -p /data/logs /data/image_cache /app/config \
    && chown -R workbench:workbench /data /app
USER workbench

EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD python3 -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8765/healthz',timeout=2).status==200 else 1)"

CMD ["python3", "server.py", "--config", "config/config.json"]
