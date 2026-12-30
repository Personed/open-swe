#!/usr/bin/env bash
set -euo pipefail

# Ensure persistent directories exist on Vertra Cloud's /app volume
mkdir -p /app/.langgraph_api /app/workspaces /app/.cache /app/.config /app/.local/share

export HOME="/app"
export XDG_CACHE_HOME="/app/.cache"
export XDG_CONFIG_HOME="/app/.config"
export XDG_DATA_HOME="/app/.local/share"
export SANDBOX_TYPE="${SANDBOX_TYPE:-local}"
export LOCAL_SANDBOX_ROOT_DIR="${LOCAL_SANDBOX_ROOT_DIR:-/app/workspaces}"

# Mirror DATABASE_URI <-> POSTGRES_URI if only one is configured
if [ -z "${POSTGRES_URI:-}" ] && [ -n "${DATABASE_URI:-}" ]; then
  export POSTGRES_URI="${DATABASE_URI}"
fi

# Authenticate internal langgraph_sdk clients against openswe.local_auth:auth
if [ -n "${OPEN_SWE_LOCAL_AUTH_TOKEN:-}" ] && [ -z "${LANGGRAPH_API_KEY:-}" ]; then
  export LANGGRAPH_API_KEY="${OPEN_SWE_LOCAL_AUTH_TOKEN}"
fi

exec /srv/open-swe/.venv/bin/langgraph dev \
  --host 0.0.0.0 \
  --port "${PORT:-8000}" \
  --no-browser \
  --no-reload \
  --allow-blocking \
  --n-jobs-per-worker "${LANGGRAPH_N_JOBS_PER_WORKER:-5}" \
  --config /srv/open-swe/langgraph.json
