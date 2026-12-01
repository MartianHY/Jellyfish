ARG PYTHON_IMAGE=python:3.12-slim

FROM ${PYTHON_IMAGE} AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_CACHE_DIR=/root/.cache/uv

WORKDIR /app

# TLS and ffprobe for validating actual generated video duration
RUN sed -i -E 's|https?://deb\.debian\.org/debian/?$|https://mirrors.tuna.tsinghua.edu.cn/debian|' /etc/apt/sources.list.d/debian.sources \
  && apt-get update \
  && apt-get install -y --no-install-recommends ca-certificates curl ffmpeg \
  && rm -rf /var/lib/apt/lists/*

# Install uv (Python package manager)
RUN pip install --no-cache-dir uv

# Leverage Docker layer caching
COPY backend/pyproject.toml backend/uv.lock ./
# Install only dependencies first (project sources/readme not copied yet)
RUN uv sync --frozen --no-dev --no-install-project

# App source
COPY backend/ ./

# Now install the project (and ensure entrypoints/imports work)
RUN uv sync --frozen --no-dev

EXPOSE 8000

CMD ["uv", "run", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

