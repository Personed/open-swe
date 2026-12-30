# Stage 1: Build the self-hosted dashboard UI bundle
FROM node:24-bookworm-slim AS ui-builder

ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0
RUN corepack enable

WORKDIR /tmp/dashboard-src

COPY package.json pnpm-lock.yaml pnpm-workspace.yaml turbo.json langgraph.json ./
COPY desktop/patches ./desktop/patches
COPY ui ./ui

RUN pnpm install --frozen-lockfile --filter open-swe-dashboard...
RUN NODE_ENV=production DASHBOARD_BASE_PATH=/ SKIP_SHELL_PRERENDER=1 NODE_OPTIONS="--max-old-space-size=3072" pnpm --filter open-swe-dashboard run build \
    && node -e ' \
      const { spawn } = require("node:child_process"); \
      const fs = require("node:fs"); \
      const env = { ...process.env, NODE_ENV: "production", PORT: "3099", HOST: "127.0.0.1", TSS_PRERENDERING: "true", DASHBOARD_API_URL: "http://127.0.0.1:8000" }; \
      const srv = spawn(process.execPath, ["ui/.output/server/index.mjs"], { env, stdio: "inherit" }); \
      (async () => { \
        try { \
          for (let i = 0; i < 60; i++) { \
            try { \
              const r = await fetch("http://127.0.0.1:3099/", { headers: { "X-TSS_SHELL": "true" }, redirect: "manual" }); \
              if (r.status === 200) { \
                const html = await r.text(); \
                if (html && html.includes("<html")) { \
                  fs.writeFileSync("ui/.output/public/_shell.html", html); \
                  console.log("Generated _shell.html (" + html.length + " bytes)"); \
                  return; \
                } \
                throw new Error("Unexpected response body: " + html.slice(0, 200)); \
              } \
              throw new Error("HTTP " + r.status + " " + r.headers.get("location")); \
            } catch (e) { \
              if (i === 59) throw e; \
            } \
            await new Promise((res) => setTimeout(res, 500)); \
          } \
        } finally { \
          srv.kill("SIGTERM"); \
        } \
      })().then(() => process.exit(0)).catch((e) => { console.error(e); process.exit(1); }); \
    ' \
    && test -s /tmp/dashboard-src/ui/.output/public/_shell.html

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
