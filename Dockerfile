# syntax=docker/dockerfile:1
FROM ghcr.io/astral-sh/uv:0.14-python3.14-trixie-slim AS build
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

FROM python:3.14-slim-trixie
WORKDIR /app
COPY --from=build /app/.venv .venv
COPY dobble dobble
RUN python -m compileall -q dobble \
 && useradd --uid 1000 --no-create-home app \
 && install -d -o app -g app /data
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 DOBBLE_DATA=/data
USER app
VOLUME /data
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=4)"]
# One worker: changes are guarded and announced within a process. Each open page holds a thread.
CMD ["gunicorn", "dobble.web:create_app()", "--bind=0.0.0.0:8080", "--workers=1", "--threads=64", \
     "--worker-tmp-dir=/dev/shm", "--graceful-timeout=5", "--no-control-socket"]
