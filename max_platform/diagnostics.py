"""Read-only MAX checks for the active Hermes profile."""

from __future__ import annotations

import asyncio
from argparse import Namespace
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx
from gateway.config import Platform, PlatformConfig, load_gateway_config
from gateway.display_config import resolve_display_setting
from gateway.status import read_runtime_status
from hermes_cli.config_effective import load_user_config_effective
from hermes_cli.profiles import get_active_profile_name

from .api import MaxApi, MaxApiError
from .httpclient import is_tls_error, max_ssl_context, new_http_client
from .settings import MaxSettings
from .state import MaxStateStore

_PROBE_TIMEOUT = 8.0
_UNVERIFIED = "не проверено"
_RUNTIME_STATES = {
    "connected": "подключён",
    "connecting": "подключается",
    "disconnected": "отключён",
    "fatal": "ошибка подключения",
    "reconnecting": "переподключается",
}


@dataclass(frozen=True)
class ApiCheck:
    tls: str = _UNVERIFIED
    token: str = _UNVERIFIED
    webhook: str = _UNVERIFIED
    usable_for_polling: bool = False


async def _check_api(settings: MaxSettings) -> ApiCheck:
    if not settings.token:
        return ApiCheck(token="отсутствует. Задайте MAX_BOT_TOKEN")
    if settings.ca_cert_path and not settings.ca_cert_path.is_file():
        return ApiCheck(tls="файл MAX_CA_CERT_PATH недоступен")
    try:
        verify = max_ssl_context(settings.ca_cert_path)
    except OSError:
        return ApiCheck(tls="не удалось загрузить сертификаты. Проверьте MAX_CA_CERT_PATH")

    connection = (
        "сертификат проверен" if settings.base_url.lower().startswith("https://") else "используется HTTP"
    )
    try:
        async with new_http_client(verify=verify, timeout=httpx.Timeout(_PROBE_TIMEOUT)) as client:
            api = MaxApi(settings.base_url, settings.token, client)
            identity = await asyncio.wait_for(api.get_me(), timeout=_PROBE_TIMEOUT)
            if not identity.get("user_id"):
                return ApiCheck(tls=connection, token="неожиданный ответ /me. Проверьте адрес API MAX")
            try:
                response = await asyncio.wait_for(api.get_subscriptions(), timeout=_PROBE_TIMEOUT)
            except (MaxApiError, TimeoutError):
                response = {}
    except MaxApiError as exc:
        if is_tls_error(exc):
            return ApiCheck(tls="проверка сертификата не прошла. Проверьте MAX_CA_CERT_PATH")
        if exc.status in (401, 403):
            return ApiCheck(tls=connection, token=f"MAX отклонил запрос /me (HTTP {exc.status})")
        if exc.status:
            return ApiCheck(tls=connection, token=f"проверка /me завершилась с HTTP {exc.status}")
        return ApiCheck(token="не удалось подключиться к MAX. Проверьте сеть и адрес API")
    except TimeoutError:
        return ApiCheck(token="MAX не ответил вовремя")
    except (httpx.InvalidURL, ValueError):
        return ApiCheck(token="проверьте адрес MAX_API_BASE")

    subscriptions = response.get("subscriptions")
    if not isinstance(subscriptions, list):
        return ApiCheck(connection, "принят (GET /me)", "список подписок недоступен", usable_for_polling=True)
    if subscriptions:
        return ApiCheck(
            connection, "принят (GET /me)", "активен. MAX приостанавливает опрос при активном webhook"
        )
    return ApiCheck(connection, "принят (GET /me)", "подписок нет", usable_for_polling=True)


def _last_poll(settings: MaxSettings) -> str:
    last_poll = MaxStateStore(settings.state_path).load().last_poll_at
    if last_poll is None:
        return "нет записи"
    return datetime.fromtimestamp(last_poll, timezone.utc).isoformat(timespec="seconds")


def run_doctor(_args: Namespace) -> None:
    """Print only fixed descriptions and safe metadata for a support report."""
    gateway = load_gateway_config()
    config = gateway.platforms.get(Platform("max"), PlatformConfig())
    display = resolve_display_setting(load_user_config_effective(), "max", "streaming")
    settings = MaxSettings.from_config(config)
    streaming = gateway.streaming.enabled_for(display)
    runtime = read_runtime_status() or {}
    platforms = runtime.get("platforms")
    max_runtime = platforms.get("max") if isinstance(platforms, dict) else None
    state = max_runtime.get("state") if isinstance(max_runtime, dict) else None
    access = "задан" if settings.allowed_users else "пуст"
    if settings.allow_all or "*" in settings.allowed_users:
        access = "открыт для всех"

    print(f"Профиль Hermes: {get_active_profile_name()}")
    print("Плагин MAX: загружен")
    print(f"MAX в профиле: {'включён' if config.enabled else 'выключен'}")
    print(f"MAX по последнему отчёту шлюза: {_RUNTIME_STATES.get(str(state), 'нет данных')}")
    print("Приём сообщений: Long Polling")
    print(f"Последний успешный опрос (UTC): {_last_poll(settings)}")
    print(f"Список доступа MAX: {access}")
    print(f"Стриминг для MAX: {'включён' if streaming else 'выключен'}")

    api = asyncio.run(_check_api(settings))
    print(f"TLS: {api.tls}")
    print(f"Токен: {api.token}")
    print(f"Webhook: {api.webhook}")
    if not (config.enabled and api.usable_for_polling):
        raise SystemExit(1)
