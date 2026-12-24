FROM ghcr.io/astral-sh/uv:0.14.0 AS uv
FROM python:3.12-slim AS development
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /opt/pms
COPY pyproject.toml uv.lock ./
ENV UV_PYTHON_DOWNLOADS=never PATH="/opt/pms/.venv/bin:$PATH"
RUN uv sync --locked --no-install-project --no-dev && uv pip check
USER 10001:10001
CMD ["python", "--version"]
