"""Registration and configuration hooks for the Hermes platform registry."""

from __future__ import annotations

from dataclasses import fields
from typing import Any, Optional

from gateway.platform_registry import PlatformEntry
from gateway.platforms._shared import (
    apply_yaml_bridge,
    config_connected_extra,
    env_is_connected,
    extra_or_secret,
    get_scoped_secret,
    seed_extra_from_env,
)

from .adapter import MaxAdapter
from .diagnostics import run_doctor
from .formatting import MAX_TEXT_LENGTH
from .setup_wizard import interactive_setup
from .standalone import standalone_send

_PLATFORM_HINT = (
    "You are communicating through MAX (max.ru). Replies are limited to 4000 characters and "
    "are split automatically. Markdown is rendered as MAX HTML. You can send files natively by "
    "writing MEDIA:/absolute/path on its own line; images, video, audio and documents are "
    "uploaded as attachments. In group chats the bot answers only when mentioned unless "
    "MAX_REQUIRE_MENTION is disabled. Approval and clarify prompts use inline buttons."
)

_ENV_SEED: tuple[tuple[str, str, Any], ...] = (
    ("MAX_BOT_TOKEN", "token", None),
    ("MAX_ALLOWED_USERS", "allowed_users", None),
    ("MAX_ALLOW_ALL_USERS", "allow_all", None),
    ("MAX_GROUP_ALLOWED_CHATS", "group_allowed_chats", None),
    ("MAX_REQUIRE_MENTION", "require_mention", None),
    ("MAX_BOT_ALIASES", "bot_aliases", None),
    ("MAX_CA_CERT_PATH", "ca_cert_path", None),
    ("MAX_API_BASE", "api_base", None),
    ("MAX_FORMAT", "format", None),
    ("MAX_NOTIFY", "notify", None),
    ("MAX_POLL_TIMEOUT", "poll_timeout", int),
    ("MAX_POLL_LIMIT", "poll_limit", int),
    ("MAX_POLL_PAUSE_SECONDS", "poll_pause", float),
    ("MAX_DEDUP_TTL_SECONDS", "dedup_ttl", float),
    ("MAX_BOOTSTRAP_MAX_AGE_SECONDS", "bootstrap_max_age", int),
    ("MAX_DOWNLOAD_MAX_MB", "download_max_mb", int),
    ("MAX_SEND_RATE_PER_CHAT", "send_rate_per_chat", float),
    ("MAX_GLOBAL_RPS", "global_rps", float),
    ("MAX_HTTP_TIMEOUT", "http_timeout", float),
    ("MAX_BACKOFF_BASE_SECONDS", "backoff_base", float),
    ("MAX_BACKOFF_MAX_SECONDS", "backoff_max", float),
    ("MAX_CALLBACK_TTL_SECONDS", "callback_ttl", float),
    ("MAX_REVEAL_USER_ID_COOLDOWN", "reveal_cooldown", int),
    ("MAX_STATE_PATH", "state_path", None),
)


def check_requirements() -> bool:
    """Passive dependency probe: only whether httpx is importable (it is a core dependency)."""
    try:
        import httpx  # noqa: F401
    except ImportError:
        return False
    return True


def validate_config(config: Any) -> bool:
    extra = getattr(config, "extra", None) or {}
    token = (
        extra_or_secret(extra, "token", "MAX_BOT_TOKEN", "")
        or getattr(config, "token", None)
        or getattr(config, "api_key", None)
        or ""
    )
    return bool(str(token).strip())


def _env_enablement() -> Optional[dict[str, Any]]:
    if not str(get_scoped_secret("MAX_BOT_TOKEN", "") or "").strip():
        return None
    return seed_extra_from_env(_ENV_SEED, home_env="MAX_HOME_CHANNEL")


def _apply_yaml_config(_yaml_cfg: dict, platform_cfg: dict) -> Optional[dict[str, Any]]:
    return apply_yaml_bridge(
        platform_cfg,
        (
            ("token", "MAX_BOT_TOKEN", "str"),
            ("api_base", "MAX_API_BASE", "str"),
            ("allowed_users", "MAX_ALLOWED_USERS", "csv"),
            ("allow_all", "MAX_ALLOW_ALL_USERS", "lower"),
            ("group_allowed_chats", "MAX_GROUP_ALLOWED_CHATS", "csv"),
            ("ca_cert_path", "MAX_CA_CERT_PATH", "str"),
            ("format", "MAX_FORMAT", "lower"),
            ("require_mention", "MAX_REQUIRE_MENTION", "lower"),
            ("bot_aliases", "MAX_BOT_ALIASES", "csv"),
        ),
    )


_env_configured = env_is_connected("MAX_BOT_TOKEN")


def _is_connected(config: Any) -> bool:
    return _env_configured(config) or validate_config(config)


def register(ctx: Any) -> None:
    """Plugin entry point — called by the Hermes plugin system."""
    kwargs: dict[str, Any] = dict(
        name="max",
        label="MAX",
        adapter_factory=MaxAdapter,
        check_fn=check_requirements,
        validate_config=validate_config,
        is_connected=_is_connected,
        config_connected_fn=config_connected_extra("token"),
        required_env=["MAX_BOT_TOKEN"],
        install_hint="Set MAX_BOT_TOKEN and install the Russian Trusted Root CA (see README).",
        env_enablement_fn=_env_enablement,
        cron_deliver_env_var="MAX_HOME_CHANNEL",
        allowed_users_env="MAX_ALLOWED_USERS",
        allow_all_env="MAX_ALLOW_ALL_USERS",
        max_message_length=MAX_TEXT_LENGTH,
        platform_hint=_PLATFORM_HINT,
        emoji="🟠",
        pii_safe=True,
        allow_update_command=True,
        dashboard_description="Connect to MAX (max.ru) through long polling.",
        docs_url="https://github.com/zaharinea/hermes-max-plugin",
        dashboard_env_vars=("MAX_BOT_TOKEN", "MAX_ALLOWED_USERS", "MAX_CA_CERT_PATH"),
        setup_fn=interactive_setup,
        standalone_sender_fn=standalone_send,
    )

    known = {f.name for f in fields(PlatformEntry)}
    for key, value in (
        ("allowlist_suppresses_pairing", True),
        ("apply_yaml_config_fn", _apply_yaml_config),
        ("display_tier", "low"),
        ("display_overrides", {"streaming": None}),
    ):
        if key in known:
            kwargs[key] = value

    ctx.register_platform(**kwargs)
    ctx.register_cli_command(
        "max-doctor",
        "Проверить подключение MAX и настройки Hermes",
        setup_fn=lambda _: None,
        handler_fn=run_doctor,
    )
