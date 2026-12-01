FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock* ./
RUN uv sync --no-dev --no-install-project
COPY . .
RUN uv sync --no-dev
ENV PATH="/app/.venv/bin:$PATH" OPSDESK_DB=/data/opsdesk.db
VOLUME /data
EXPOSE 8000
CMD ["sh", "entrypoint.sh"]  # sh, so a host that drops the exec bit still starts
