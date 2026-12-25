# TraceOps API + MCP server. Multi-stage: build wheels once, ship a slim non-root runtime.
FROM python:3.12-slim AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /src
COPY pyproject.toml README.md ./
COPY traceops ./traceops
RUN pip wheel --wheel-dir /wheels ".[llm]"

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    TRACEOPS_DATA_DIR=/app/var PORT=10000
RUN useradd --create-home --uid 10001 app
COPY --from=build /wheels /wheels
RUN pip install --no-index --find-links=/wheels traceops-mcp[llm] && rm -rf /wheels
WORKDIR /app
RUN mkdir -p /app/var && chown app:app /app/var
USER app
EXPOSE 10000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request,os;urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/health')"
# One worker: SQLite trace writes stay single-process; 0.1-CPU free instances gain nothing from more.
CMD ["sh", "-c", "exec uvicorn traceops.app:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*' --no-access-log"]
