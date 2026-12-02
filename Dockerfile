# syntax=docker/dockerfile:1
# geo-gate as a container: the Try-it page, the report and the API on port 8000.
#
#   docker build -t geo-gate .
#   docker run --rm -p 8000:8000 -v geo-gate-data:/data geo-gate
#
# Optional: -e GEO_GATE_API_TOKEN=... (turns on POST /check and /track),
#           -e ANTHROPIC_API_KEY=... -e GEO_GATE_PROVIDER=anthropic (claim review, tracker).

ARG PYTHON_VERSION=3.12

# --------------------------------------------------------------------------- build
FROM python:${PYTHON_VERSION}-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.8 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /src
# Dependencies first, so a code change does not reinstall them.
COPY pyproject.toml README.md LICENSE ./
COPY geo_gate/__init__.py geo_gate/__init__.py
RUN uv venv /opt/venv \
 && uv pip install --python /opt/venv/bin/python "anthropic>=2.14,<3" "pyyaml>=6.0"
COPY geo_gate ./geo_gate
RUN uv pip install --python /opt/venv/bin/python --no-deps .

# --------------------------------------------------------------------------- runtime
FROM python:${PYTHON_VERSION}-slim
LABEL org.opencontainers.image.title="geo-gate" \
      org.opencontainers.image.description="Pre-publish content checks and AI-search visibility tracking" \
      org.opencontainers.image.source="https://github.com/laavanjan/geo-gate" \
      org.opencontainers.image.licenses="MIT"
RUN useradd --system --uid 10001 --home-dir /app --shell /usr/sbin/nologin geogate \
 && mkdir -p /data && chown geogate /data
COPY --from=build /opt/venv /opt/venv
WORKDIR /app
COPY config ./config
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    GEO_GATE_DB=/data/geo_gate.db \
    GEO_GATE_CONFIG=/app/config/tracker.yaml \
    GEO_GATE_PROVIDER=none
USER geogate
EXPOSE 8000
VOLUME ["/data"]
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"]
ENTRYPOINT ["geo-gate"]
CMD ["serve", "--host", "0.0.0.0", "--port", "8000"]
