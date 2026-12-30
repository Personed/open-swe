"""Admin-managed encrypted runtime environment overrides stored in PostgreSQL.

Lets admins configure LLM API keys, GitHub OAuth / GitHub App, Slack, Linear,
and Sandbox/LangSmith settings directly from the web dashboard without editing
hosting environment variables or restarting the container.

Bootstrap/infrastructure secrets (database URI/TLS, encryption key, JWT secret,
local auth token, server URL/port) are intentionally excluded so the server
cannot lock itself out of PostgreSQL or invalidate active sessions.
"""

import logging
import os
from dataclasses import dataclass
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text

from openswe.config import ENV
from openswe.dashboard.deps import ADMIN_DEP
from openswe.database import postgres
from openswe.encryption import EncryptionKeyMissingError, decrypt_token, encrypt_token
from openswe.utils.dashboard_links import dashboard_api_base_url

logger = logging.getLogger(__name__)

router = APIRouter(tags=["admin-runtime-env"])

CategoryId = Literal["llm", "github", "slack", "linear", "sandbox"]

_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS open_swe.runtime_env_overrides (
    key TEXT PRIMARY KEY,
    encrypted_value TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_by TEXT NOT NULL DEFAULT ''
)
"""


@dataclass(frozen=True)
class ManagedEnvSpec:
    key: str
    category: CategoryId
    label: str
    description: str
    secret: bool = False
    multiline: bool = False
    placeholder: str = ""


CATEGORIES: tuple[dict[str, str], ...] = (
    {
        "id": "llm",
        "title": "LLM Providers & Models",
        "description": "API keys and default model selection for coding, review, and chat agents.",
    },
    {
        "id": "github",
        "title": "GitHub OAuth & App",
        "description": "Enable GitHub OAuth sign-in, repository access, and pull request automation.",
    },
    {
        "id": "slack",
        "title": "Slack",
        "description": "Slack bot credentials and event/OAuth settings.",
    },
    {
        "id": "linear",
        "title": "Linear",
        "description": "Linear API key and webhook signing secret.",
    },
    {
        "id": "sandbox",
        "title": "Sandbox & Tracing",
        "description": "Execution sandbox provider and optional LangSmith tracing/gateway settings.",
    },
)

MANAGED_ENV_VARS: tuple[ManagedEnvSpec, ...] = (
    # LLM Providers & Models
    ManagedEnvSpec(
        key="OPENAI_API_KEY",
        category="llm",
        label="OpenAI API Key",
        description="Direct API key for openai:* models.",
        secret=True,
        placeholder="sk-...",
    ),
    ManagedEnvSpec(
        key="ANTHROPIC_API_KEY",
        category="llm",
        label="Anthropic API Key",
        description="Direct API key for anthropic:* models.",
        secret=True,
        placeholder="sk-ant-...",
    ),
    ManagedEnvSpec(
        key="GOOGLE_API_KEY",
        category="llm",
        label="Google AI API Key",
        description="Direct API key for google_genai:* (Gemini) models.",
        secret=True,
        placeholder="AIza...",
    ),
    ManagedEnvSpec(
        key="FIREWORKS_API_KEY",
        category="llm",
        label="Fireworks API Key",
        description="Direct API key for fireworks:* models.",
        secret=True,
        placeholder="fw_...",
    ),
    ManagedEnvSpec(
        key="EXA_API_KEY",
        category="llm",
        label="Exa Search API Key",
        description="Optional web search key for agent research tools.",
        secret=True,
        placeholder="exa-...",
    ),
    ManagedEnvSpec(
        key="LLM_MODEL_ID",
        category="llm",
        label="Default Model ID",
        description="Provider-prefixed model id used when no workspace override applies.",
        placeholder="anthropic:claude-sonnet-4-5",
    ),
    ManagedEnvSpec(
        key="LLM_FALLBACK_MODEL_ID",
        category="llm",
        label="Fallback Model ID",
        description="Optional backup model if the primary provider fails.",
        placeholder="openai:gpt-5.2",
    ),
    ManagedEnvSpec(
        key="LLM_REASONING_EFFORT",
        category="llm",
        label="Default Reasoning Effort",
        description="One of: low, medium, high, max.",
        placeholder="medium",
    ),
    # GitHub OAuth & App
    ManagedEnvSpec(
        key="GITHUB_APP_CLIENT_ID",
        category="github",
        label="GitHub Client ID",
        description="Client ID from a GitHub App or GitHub OAuth App (enables GitHub OAuth login).",
        placeholder="Iv23li...",
    ),
    ManagedEnvSpec(
        key="GITHUB_APP_CLIENT_SECRET",
        category="github",
        label="GitHub Client Secret",
        description="Client Secret matching the GitHub Client ID above.",
        secret=True,
    ),
    ManagedEnvSpec(
        key="GITHUB_APP_ID",
        category="github",
        label="GitHub App ID",
        description="Numeric GitHub App ID (required for App installation tokens & automated PRs).",
        placeholder="123456",
    ),
    ManagedEnvSpec(
        key="GITHUB_APP_INSTALLATION_ID",
        category="github",
        label="GitHub App Installation ID",
        description="Default installation ID for repositories the App can access.",
        placeholder="12345678",
    ),
    ManagedEnvSpec(
        key="GITHUB_APP_PRIVATE_KEY",
        category="github",
        label="GitHub App Private Key (PEM)",
        description="Full PEM private key used to sign GitHub App JWTs.",
        secret=True,
        multiline=True,
        placeholder="-----BEGIN RSA PRIVATE KEY-----\n...\n-----END RSA PRIVATE KEY-----",
    ),
    ManagedEnvSpec(
        key="GITHUB_WEBHOOK_SECRET",
        category="github",
        label="GitHub Webhook Secret",
        description="HMAC secret verifying incoming GitHub webhooks.",
        secret=True,
    ),
    ManagedEnvSpec(
        key="ALLOWED_GITHUB_USERS",
        category="github",
        label="Allowed GitHub Users",
        description="Comma-separated GitHub logins permitted to sign in.",
        placeholder="Personed",
    ),
    ManagedEnvSpec(
        key="ALLOWED_GITHUB_ORGS",
        category="github",
        label="Allowed GitHub Orgs",
        description="Comma-separated GitHub orgs whose members can sign in.",
        placeholder="my-org",
    ),
    ManagedEnvSpec(
        key="CONFIGURED_ADMINS",
        category="github",
        label="Admin Users",
        description="Comma-separated GitHub logins or emails with admin privileges.",
        placeholder="Personed",
    ),
    # Slack
    ManagedEnvSpec(
        key="SLACK_BOT_TOKEN",
        category="slack",
        label="Slack Bot Token",
        description="Bot User OAuth Token (xoxb-...).",
        secret=True,
        placeholder="xoxb-...",
    ),
    ManagedEnvSpec(
        key="SLACK_SIGNING_SECRET",
        category="slack",
        label="Slack Signing Secret",
        description="HMAC secret verifying Slack webhook requests.",
        secret=True,
    ),
    ManagedEnvSpec(
        key="SLACK_APP_ID",
        category="slack",
        label="Slack App ID",
        description="Slack app ID (A...).",
        placeholder="A0123456789",
    ),
    ManagedEnvSpec(
        key="SLACK_CLIENT_ID",
        category="slack",
        label="Slack Client ID",
        description="Client ID for Sign in with Slack.",
    ),
    ManagedEnvSpec(
        key="SLACK_CLIENT_SECRET",
        category="slack",
        label="Slack Client Secret",
        description="Client Secret for Sign in with Slack.",
        secret=True,
    ),
    ManagedEnvSpec(
        key="SLACK_BOT_USER_ID",
        category="slack",
        label="Slack Bot User ID",
        description="Bot member ID (U...) for mention detection.",
        placeholder="U0123456789",
    ),
    ManagedEnvSpec(
        key="SLACK_BOT_USERNAME",
        category="slack",
        label="Slack Bot Username",
        description="Bot handle for readable conversation context.",
        placeholder="open-swe",
    ),
    ManagedEnvSpec(
        key="SLACK_ALERTS_CHANNEL_ID",
        category="slack",
        label="Slack Alerts Channel ID",
        description="Optional channel ID for operational alerts.",
        placeholder="C0123456789",
    ),
    # Linear
    ManagedEnvSpec(
        key="LINEAR_API_KEY",
        category="linear",
        label="Linear API Key",
        description="API key for Linear issue integration.",
        secret=True,
        placeholder="lin_api_...",
    ),
    ManagedEnvSpec(
        key="LINEAR_WEBHOOK_SECRET",
        category="linear",
        label="Linear Webhook Secret",
        description="HMAC secret verifying Linear webhooks.",
        secret=True,
    ),
    # Sandbox & Tracing
    ManagedEnvSpec(
        key="SANDBOX_TYPE",
        category="sandbox",
        label="Sandbox Provider",
        description="One of: local, langsmith, daytona, e2b, modal, runloop.",
        placeholder="local",
    ),
    ManagedEnvSpec(
        key="LOCAL_SANDBOX_ROOT_DIR",
        category="sandbox",
        label="Local Sandbox Root Dir",
        description="Persistent directory for local sandbox workspaces.",
        placeholder="/app/workspaces",
    ),
    ManagedEnvSpec(
        key="DAYTONA_API_KEY",
        category="sandbox",
        label="Daytona API Key",
        description="API key for Daytona remote sandboxes.",
        secret=True,
    ),
    ManagedEnvSpec(
        key="E2B_API_KEY",
        category="sandbox",
        label="E2B API Key",
        description="API key for E2B remote sandboxes.",
        secret=True,
    ),
    ManagedEnvSpec(
        key="LANGSMITH_API_KEY",
        category="sandbox",
        label="LangSmith API Key",
        description="Optional API key for LangSmith tracing and sandboxes.",
        secret=True,
        placeholder="lsv2_...",
    ),
    ManagedEnvSpec(
        key="LANGSMITH_TRACING",
        category="sandbox",
        label="LangSmith Tracing",
        description="Set to true or false.",
        placeholder="false",
    ),
    ManagedEnvSpec(
        key="LANGSMITH_PROJECT",
        category="sandbox",
        label="LangSmith Project",
        description="Project name for traces in LangSmith.",
        placeholder="open-swe",
    ),
    ManagedEnvSpec(
        key="LANGSMITH_GATEWAY_ENABLED",
        category="sandbox",
        label="LangSmith LLM Gateway Enabled",
        description="Set to true to route LLM calls through LangSmith Gateway, false for direct keys.",
        placeholder="false",
    ),
    ManagedEnvSpec(
        key="LANGSMITH_GATEWAY_API_KEY",
        category="sandbox",
        label="LangSmith Gateway API Key",
        description="Optional key with gateway:invoke permission.",
        secret=True,
    ),
)

_SPEC_BY_KEY: dict[str, ManagedEnvSpec] = {spec.key: spec for spec in MANAGED_ENV_VARS}
_BASE_ENV: dict[str, str] | None = None
_DB_OVERRIDE_KEYS: set[str] = set()


def _snapshot_base_env() -> dict[str, str]:
    global _BASE_ENV
    if _BASE_ENV is None:
        _BASE_ENV = {
            spec.key: val
            for spec in MANAGED_ENV_VARS
            if (val := os.environ.get(spec.key, "").strip())
        }
    return _BASE_ENV


def _mask_secret(value: str) -> str:
    if len(value) >= 12:
        return f"{value[:4]}••••{value[-4:]}"
    return "••••••••"


def _apply_env(key: str, value: str | None) -> None:
    base_env = _snapshot_base_env()
    if value is None:
        _DB_OVERRIDE_KEYS.discard(key)
        base_val = base_env.get(key)
        if base_val is not None:
            os.environ[key] = base_val
        else:
            os.environ.pop(key, None)
        return
    os.environ[key] = value
    _DB_OVERRIDE_KEYS.add(key)


async def ensure_table() -> None:
    async with postgres.transaction() as conn:
        await conn.execute(text(_TABLE_SQL))


async def hydrate_runtime_env() -> int:
    """Load encrypted env overrides from PostgreSQL into ``os.environ``."""
    _snapshot_base_env()
    if not postgres.configured():
        return 0
    await ensure_table()
    async with postgres.connection() as conn:
        result = await conn.execute(
            text("SELECT key, encrypted_value FROM open_swe.runtime_env_overrides")
        )
        rows = result.fetchall()
    applied = 0
    for key, encrypted_value in rows:
        if key not in _SPEC_BY_KEY:
            continue
        decrypted = decrypt_token(encrypted_value)
        if decrypted:
            _apply_env(key, decrypted)
            applied += 1
    logger.info("Hydrated runtime environment overrides", extra={"override_count": applied})
    return applied


def _build_response() -> dict[str, Any]:
    base_env = _snapshot_base_env()
    by_category: dict[str, list[dict[str, Any]]] = {cat["id"]: [] for cat in CATEGORIES}
    for spec in MANAGED_ENV_VARS:
        current = os.environ.get(spec.key, "").strip()
        in_db = spec.key in _DB_OVERRIDE_KEYS
        has_base = spec.key in base_env
        if in_db:
            source = "database"
        elif current:
            source = "env"
        else:
            source = "unset"
        by_category[spec.category].append(
            {
                "key": spec.key,
                "category": spec.category,
                "label": spec.label,
                "description": spec.description,
                "secret": spec.secret,
                "multiline": spec.multiline,
                "placeholder": spec.placeholder,
                "is_set": bool(current),
                "source": source,
                "value": None if spec.secret else (current or ""),
                "masked_preview": _mask_secret(current) if (spec.secret and current) else None,
                "has_base_env": has_base,
            }
        )
    api_base = dashboard_api_base_url()
    callback_url = f"{api_base}/dashboard/api/auth/callback" if api_base else "/dashboard/api/auth/callback"
    return {
        "github_oauth_callback_url": callback_url,
        "github_oauth_ready": bool(
            ENV.GITHUB_APP_CLIENT_ID.optional() and ENV.GITHUB_APP_CLIENT_SECRET.optional()
        ),
        "categories": [
            {
                **cat,
                "variables": by_category[cat["id"]],
            }
            for cat in CATEGORIES
        ],
    }


class RuntimeEnvUpdate(BaseModel):
    updates: dict[str, str | None] = Field(default_factory=dict)


@router.get("/admin/runtime-env")
async def get_runtime_env(_session: dict[str, Any] = ADMIN_DEP) -> dict[str, Any]:
    """Return managed runtime environment metadata (secrets are always masked)."""
    return _build_response()


@router.put("/admin/runtime-env")
async def update_runtime_env(
    body: RuntimeEnvUpdate,
    session: dict[str, Any] = ADMIN_DEP,
) -> dict[str, Any]:
    """Persist encrypted runtime environment overrides and apply them live."""
    unknown = sorted(key for key in body.updates if key not in _SPEC_BY_KEY)
    if unknown:
        raise HTTPException(
            400,
            f"Unsupported environment variable(s): {', '.join(unknown)}",
        )
    if not body.updates:
        return _build_response()
    if not postgres.configured():
        raise HTTPException(503, "PostgreSQL is required to save runtime environment overrides")

    _snapshot_base_env()
    await ensure_table()
    updated_by = str(session.get("sub") or "admin")
    touched_keys: list[str] = []

    try:
        async with postgres.transaction() as conn:
            for key, raw_value in body.updates.items():
                trimmed = raw_value.strip() if isinstance(raw_value, str) else ""
                if raw_value is None or not trimmed:
                    await conn.execute(
                        text("DELETE FROM open_swe.runtime_env_overrides WHERE key = :key"),
                        {"key": key},
                    )
                else:
                    encrypted = encrypt_token(trimmed)
                    await conn.execute(
                        text(
                            """
                            INSERT INTO open_swe.runtime_env_overrides (key, encrypted_value, updated_at, updated_by)
                            VALUES (:key, :encrypted_value, now(), :updated_by)
                            ON CONFLICT (key) DO UPDATE SET
                                encrypted_value = EXCLUDED.encrypted_value,
                                updated_at = now(),
                                updated_by = EXCLUDED.updated_by
                            """
                        ),
                        {
                            "key": key,
                            "encrypted_value": encrypted,
                            "updated_by": updated_by,
                        },
                    )
                touched_keys.append(key)
    except EncryptionKeyMissingError as exc:
        raise HTTPException(
            500, "TOKEN_ENCRYPTION_KEY must be configured to encrypt saved variables"
        ) from exc

    for key in touched_keys:
        raw_value = body.updates[key]
        trimmed = raw_value.strip() if isinstance(raw_value, str) else ""
        _apply_env(key, trimmed or None)

    if any(k.startswith("GITHUB_APP_") for k in touched_keys):
        from openswe.github.app import clear_app_token_cache

        clear_app_token_cache()

    if "CONFIGURED_ADMINS" in touched_keys:
        from openswe.dashboard.admin import configured_admins
        from openswe.users import User

        admins = configured_admins()
        if admins:
            await User.sync_admins(admins)

    logger.info(
        "Updated runtime environment overrides",
        extra={"updated_keys": sorted(touched_keys), "updated_by": updated_by},
    )
    return _build_response()
