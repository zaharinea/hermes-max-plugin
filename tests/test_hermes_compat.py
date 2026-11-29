"""Exercise the installed plugin through the real Hermes runtime and a fake MAX API."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import ssl
import sys
import time
from contextlib import suppress
from pathlib import Path
from unittest.mock import patch

import hermes_yaml
import httpx
import pytest
from gateway.config import Platform, load_gateway_config
from gateway.display_config import resolve_display_setting
from gateway.platform_registry import platform_registry
from gateway.platforms.event import MessageType
from gateway.stream_consumer import GatewayStreamConsumer, StreamConsumerConfig
from hermes_cli.config_effective import load_user_config_effective
from hermes_cli.plugins import get_plugin_manager

from max_platform.formatting import render_chunks

CHAT_ID = "333333333"
USER_ID = "111111111"
TOKEN = "test-max-token"


@pytest.fixture
def installed_max(tmp_path):
    home = tmp_path / "hermes"
    plugin = home / "plugins" / "max-platform"
    plugin.mkdir(parents=True)
    bundled = home / "bundled"
    bundled.mkdir()
    source = Path(__file__).resolve().parents[1]
    for name in ("__init__.py", "plugin.yaml"):
        shutil.copy2(source / name, plugin / name)
    shutil.copytree(
        source / "max_platform", plugin / "max_platform", ignore=shutil.ignore_patterns("__pycache__")
    )

    # Hermes can write environment values while bridging YAML to gateway config.
    with patch.dict(os.environ):
        for key in tuple(os.environ):
            if key.startswith("MAX_"):
                del os.environ[key]
        os.environ.update(
            HERMES_HOME=str(home),
            HERMES_BUNDLED_PLUGINS=str(bundled),
            HERMES_ENABLE_PROJECT_PLUGINS="0",
            HERMES_GATEWAY_LOCK_DIR=str(home / "gateway-locks"),
        )
        config_path = home / "config.yaml"
        config_path.write_text("plugins:\n  enabled: [max-platform]\n", encoding="utf-8")
        manager = get_plugin_manager()
        try:
            yield config_path
        finally:
            manager.unload()


@pytest.fixture
def env_max(installed_max, monkeypatch):
    monkeypatch.setenv("MAX_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("MAX_ALLOWED_USERS", USER_ID)
    monkeypatch.setenv("MAX_HOME_CHANNEL", CHAT_ID)
    return load_gateway_config()


def test_env_discovers_and_enables_installed_max(env_max):
    platform = Platform("max")
    assert platform in env_max.get_connected_platforms()
    config = env_max.platforms[platform]
    assert config.enabled
    assert config.extra["token"] == TOKEN
    assert config.home_channel.chat_id == CHAT_ID

    entry = platform_registry.get("max")
    assert entry is not None
    assert entry.allowed_users_env == "MAX_ALLOWED_USERS"
    assert entry.cron_deliver_env_var == "MAX_HOME_CHANNEL"
    assert entry.standalone_sender_fn is not None


@pytest.mark.parametrize(
    ("enabled", "max_override", "expected"), [(True, None, True), (True, False, False), (False, True, False)]
)
def test_installed_max_inherits_gateway_streaming(installed_max, enabled, max_override, expected):
    config = {"plugins": {"enabled": ["max-platform"]}, "streaming": {"enabled": enabled}}
    if max_override is not None:
        config["display"] = {"platforms": {"max": {"streaming": max_override}}}
    installed_max.write_text(hermes_yaml.safe_dump(config), encoding="utf-8")
    gateway = load_gateway_config()
    assert platform_registry.get("max") is not None
    display = load_user_config_effective(installed_max)
    assert gateway.streaming.enabled_for(resolve_display_setting(display, "max", "streaming")) is expected
    assert resolve_display_setting(display, "max", "interim_assistant_messages") is False


@pytest.mark.parametrize(
    ("kind", "expected", "exit_code"),
    [
        ("missing", "Токен: отсутствует", 1),
        ("tls", "TLS: проверка сертификата не прошла", 1),
        ("unauthorized", "Токен: MAX отклонил запрос /me (HTTP 401)", 1),
        ("polling", "Webhook: подписок нет", 0),
        ("webhook", "Webhook: активен", 1),
    ],
)
def test_installed_doctor_reports_safe_connection_status(
    installed_max, monkeypatch, capsys, kind, expected, exit_code
):
    installed_max.write_text(
        "plugins:\n  enabled: [max-platform]\nstreaming:\n  enabled: true\n", encoding="utf-8"
    )
    if kind != "missing":
        monkeypatch.setenv("MAX_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("MAX_ALLOWED_USERS", USER_ID)
    config = load_gateway_config()
    command = get_plugin_manager()._cli_commands["max-doctor"]["handler_fn"]
    module = sys.modules[command.__module__]
    settings = module.MaxSettings.from_config(config.platforms.get(Platform("max")))
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    settings.state_path.write_text(
        json.dumps({"last_poll_at": 1_700_000_000, "marker": "secret-marker", "bot_id": "private-bot-id"}),
        encoding="utf-8",
    )
    requests = []

    def max_api(request):
        assert request.headers["authorization"] == TOKEN
        assert request.method == "GET"
        requests.append(request.url.path)
        if request.url.path == "/me":
            if kind == "tls":
                raise httpx.ConnectError("private message") from ssl.SSLCertVerificationError(
                    "private certificate"
                )
            if kind == "unauthorized":
                return httpx.Response(401, json={"message": "private message"})
            return httpx.Response(200, json={"user_id": "private-bot-id"})
        assert request.url.path == "/subscriptions"
        subscriptions = [{"url": "https://example.test/private-path"}] if kind == "webhook" else []
        return httpx.Response(200, json={"subscriptions": subscriptions})

    monkeypatch.setattr(
        module, "new_http_client", lambda **kwargs: httpx.AsyncClient(transport=httpx.MockTransport(max_api))
    )
    if exit_code:
        with pytest.raises(SystemExit) as exc:
            command(None)
        assert exc.value.code == exit_code
    else:
        command(None)

    output = capsys.readouterr().out
    assert expected in output
    assert "Стриминг для MAX: включён" in output
    assert "Последний успешный опрос (UTC): 2023-11-14T22:13:20+00:00" in output
    assert all(
        value not in output for value in (TOKEN, USER_ID, "private-", "secret-marker", "private message")
    )
    expected_requests = [] if kind == "missing" else ["/me"]
    if kind in {"polling", "webhook"}:
        expected_requests.append("/subscriptions")
    assert requests == expected_requests


def test_env_credentials_do_not_enable_an_unapproved_plugin(installed_max, monkeypatch):
    installed_max.write_text("plugins:\n  enabled: []\n", encoding="utf-8")
    monkeypatch.setenv("MAX_BOT_TOKEN", TOKEN)

    config = load_gateway_config()

    assert "max" not in {platform.value for platform in config.get_connected_platforms()}
    assert platform_registry.get("max") is None


@pytest.mark.parametrize("enabled", [True, False])
def test_yaml_platform_enablement(installed_max, monkeypatch, enabled):
    installed_max.write_text(
        hermes_yaml.safe_dump(
            {
                "plugins": {"enabled": ["max-platform"]},
                "gateway": {
                    "platforms": {
                        "max": {
                            "enabled": enabled,
                            "reply_to_mode": "all",
                            "extra": {"token": TOKEN, "allowed_users": [USER_ID], "format": "plain"},
                        }
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    if not enabled:
        monkeypatch.setenv("MAX_BOT_TOKEN", "env-token")
    config = load_gateway_config()
    platform = Platform("max")
    assert config.platforms[platform].enabled is enabled
    assert (platform in config.get_connected_platforms()) is enabled
    if enabled:
        adapter = platform_registry.create_adapter("max", config.platforms[platform])
        assert adapter is not None and adapter.config.extra["format"] == "plain"
        assert adapter._reply_to_mode == "all"


@pytest.mark.asyncio
async def test_gateway_handles_max_update_and_sends_formatted_reply(
    env_max, installed_max, message_update, monkeypatch
):
    adapter = platform_registry.create_adapter("max", env_max.platforms[Platform("max")])
    assert adapter is not None
    now_ms = int(time.time() * 1000)
    allowed = message_update(ts=now_ms, mid="allowed")
    denied = message_update(ts=now_ms, mid="denied", user_id=222222222)
    next_marker = asyncio.get_running_loop().create_future()
    delivered = asyncio.Event()
    events = []
    sent = []

    async def run_turn(event):
        events.append(event)
        return "Use `value`.\n\n```python\nprint('<value>')\n```"

    async def max_api(request):
        assert request.headers["authorization"] == TOKEN
        route = (request.method, request.url.path)
        if route == ("GET", "/me"):
            return httpx.Response(200, json={"user_id": 999000111})
        if route == ("GET", "/updates"):
            marker = request.url.params.get("marker")
            if marker is None:
                return httpx.Response(200, json={"updates": [denied, allowed, allowed], "marker": 42})
            next_marker.set_result(marker)
            await asyncio.Future()  # The adapter cancels the outstanding long poll on disconnect.
        if route == ("POST", "/messages"):
            sent.append((request.url.params["chat_id"], json.loads(request.content)))
            delivered.set()
            return httpx.Response(200, json={"message": {"body": {"mid": "reply-1"}}})
        if route in {("PATCH", "/me/commands"), ("POST", f"/chats/{CHAT_ID}/actions")}:
            return httpx.Response(200, json={})
        pytest.fail(f"Unexpected MAX call: {route}")

    client = httpx.AsyncClient(transport=httpx.MockTransport(max_api))
    monkeypatch.setattr(sys.modules[type(adapter).__module__], "new_http_client", lambda **kwargs: client)
    adapter.set_message_handler(run_turn)
    try:
        assert await adapter.connect()
        await asyncio.wait_for(delivered.wait(), timeout=5)
        assert await asyncio.wait_for(next_marker, timeout=5) == "42"
    finally:
        await adapter.disconnect()
    assert client.is_closed
    assert len(events) == 1
    event = events[0]
    assert event.message_type == MessageType.TEXT
    assert event.text == allowed["message"]["body"]["text"]
    assert event.source.platform == Platform("max")
    assert event.source.chat_id == CHAT_ID
    assert event.source.user_id == USER_ID
    assert event.message_id == "allowed"
    assert len(sent) == 1
    chat_id, payload = sent[0]
    assert chat_id == CHAT_ID
    assert payload["format"] == "html"
    assert payload["link"] == {"type": "reply", "mid": "allowed"}
    assert "<code>value</code>" in payload["text"]
    assert "<pre><code " in payload["text"] and "</code></pre>" in payload["text"]
    assert "print('&lt;value&gt;')" in payload["text"]
    state = json.loads((installed_max.parent / "max" / "state.json").read_text(encoding="utf-8"))
    assert state["marker"] == 42
    assert state["last_poll_at"] >= now_ms / 1000
    assert [key for key, _timestamp in state["recent"]] == ["msg:allowed"]


@pytest.mark.asyncio
async def test_gateway_stream_edits_one_message_and_sends_long_code_once(env_max, monkeypatch):
    adapter = platform_registry.create_adapter("max", env_max.platforms[Platform("max")])
    assert adapter is not None
    sent, edited = [], []
    first_send = asyncio.Event()
    first_edit = asyncio.Event()
    oversized_frame = asyncio.Event()
    original_edit = adapter.edit_message

    async def watch_edit(*args, **kwargs):
        result = await original_edit(*args, **kwargs)
        if result.raw_response == {"skipped": True}:
            oversized_frame.set()
        return result

    monkeypatch.setattr(adapter, "edit_message", watch_edit)

    def max_api(request):
        assert request.url.path == "/messages"
        body = json.loads(request.content)
        if request.method == "POST":
            assert request.url.params["chat_id"] == CHAT_ID
            sent.append(body)
            first_send.set()
            return httpx.Response(200, json={"message": {"body": {"mid": f"mid-{len(sent)}"}}})
        assert request.method == "PUT"
        edited.append((request.url.params["message_id"], body))
        first_edit.set()
        return httpx.Response(200, json={"success": True})

    first = "```python\nprint('<first>')\n"
    second = "print('<second>')\n"
    tail = "    print('<&>')\n" * 650 + "```"
    content = first + second + tail
    async with httpx.AsyncClient(transport=httpx.MockTransport(max_api)) as client:
        adapter_module = sys.modules[type(adapter).__module__]
        adapter._api = adapter_module.MaxApi("https://example.test", TOKEN, client)
        consumer = GatewayStreamConsumer(
            adapter,
            CHAT_ID,
            StreamConsumerConfig(edit_interval=0, buffer_threshold=1, cursor=""),
            initial_reply_to_id="source-mid",
        )
        task = asyncio.create_task(consumer.run())
        try:
            consumer.on_delta(first)
            await asyncio.wait_for(first_send.wait(), timeout=5)
            consumer.on_delta(second)
            await asyncio.wait_for(first_edit.wait(), timeout=5)
            consumer.on_delta(tail)
            await asyncio.wait_for(oversized_frame.wait(), timeout=5)
            assert len(sent) == 1
            assert len(edited) == 1
            consumer.finish(content)
            await asyncio.wait_for(task, timeout=15)
        finally:
            if not task.done():
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

    assert consumer.final_content_delivered
    quote = {"type": "reply", "mid": "source-mid"}
    assert sent[0]["link"] == quote
    assert all(mid == "mid-1" and body["link"] == quote for mid, body in edited)
    assert "print('&lt;second&gt;')" in edited[0][1]["text"]
    assert all("link" not in payload for payload in sent[1:])
    assert [edited[-1][1]["text"], *(payload["text"] for payload in sent[1:])] == render_chunks(
        content, "html"
    )


def test_cron_delivers_to_max_home_channel_without_gateway(env_max, monkeypatch):
    from cron.scheduler_delivery import _deliver_result

    entry = platform_registry.get("max")
    assert entry is not None and entry.standalone_sender_fn is not None
    sent = []

    def max_api(request):
        assert request.method == "POST" and request.url.path == "/messages"
        assert request.headers["authorization"] == TOKEN
        sent.append((request.url.params["chat_id"], json.loads(request.content)["text"]))
        return httpx.Response(200, json={"message": {"body": {"mid": "cron-1"}}})

    client = httpx.AsyncClient(transport=httpx.MockTransport(max_api))
    monkeypatch.setattr(
        sys.modules[entry.standalone_sender_fn.__module__], "new_http_client", lambda **kwargs: client
    )
    error = _deliver_result({"id": "compat-cron", "name": "Compat test", "deliver": "max"}, "cron result")
    assert error is None
    assert len(sent) == 1
    chat_id, text = sent[0]
    assert chat_id == CHAT_ID and "cron result" in text
    assert client.is_closed
