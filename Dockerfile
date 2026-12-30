# Stage 1: Build the self-hosted dashboard UI bundle
FROM node:24-bookworm-slim AS ui-builder

ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0
RUN corepack enable

WORKDIR /tmp/dashboard-src

COPY package.json pnpm-lock.yaml pnpm-workspace.yaml turbo.json langgraph.json ./
COPY desktop/patches ./desktop/patches
COPY ui ./ui

RUN pnpm install --frozen-lockfile --filter open-swe-dashboard...
RUN DASHBOARD_BASE_PATH=/ NODE_OPTIONS="--max-old-space-size=3072" pnpm --filter open-swe-dashboard run build \
    && test -f /tmp/dashboard-src/ui/.output/public/_shell.html

# Stage 2: Runtime (LangGraph dev server + FastAPI + bundled UI)
FROM python:3.14-slim-bookworm AS runtime

COPY --from=ghcr.io/astral-sh/uv:0.6.14 /uv /uvx /usr/local/bin/

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        git \
        curl \
        ca-certificates \
        ripgrep \
        build-essential \
        libpq5 \
    && rm -rf /var/lib/apt/lists/*

# Vertra Cloud mounts the persistent disk at /app; keep image code in /srv/open-swe
WORKDIR /srv/open-swe

COPY pyproject.toml uv.lock README.md langgraph.json ./
COPY openswe ./openswe
COPY scripts/stamp_build_info.py scripts/vertracloud-entrypoint.sh ./scripts/

RUN UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy uv sync --frozen --no-dev

COPY --from=ui-builder /tmp/dashboard-src/ui/.output/public /opt/open-swe-dashboard

ARG SOURCE_COMMIT=
RUN mkdir -p /opt/open-swe-backend \
    && SOURCE_COMMIT="$SOURCE_COMMIT" /srv/open-swe/.venv/bin/python /srv/open-swe/scripts/stamp_build_info.py /opt/open-swe-backend /opt/open-swe-dashboard

RUN rm -rf /srv/open-swe/.langgraph_api \
    && ln -s /app/.langgraph_api /srv/open-swe/.langgraph_api

RUN chmod +x /srv/open-swe/scripts/vertracloud-entrypoint.sh \
    && chmod -R a+rX /srv/open-swe /opt/open-swe-dashboard /opt/open-swe-backend

ENV DASHBOARD_STATIC_DIR=/opt/open-swe-dashboard \
    PATH="/srv/open-swe/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    SANDBOX_TYPE=local \
    LOCAL_SANDBOX_ROOT_DIR=/app/workspaces

EXPOSE 8000

ENTRYPOINT ["/srv/open-swe/scripts/vertracloud-entrypoint.sh"]
