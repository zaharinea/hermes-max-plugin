"""Shared HTTP client factory for the MAX adapter.

Kept in its own module so the adapter and the standalone sender build the same
SSRF-guarded client. Tests monkeypatch ``adapter.new_http_client``.
"""

from __future__ import annotations

import ssl
from pathlib import Path
from typing import Any, Optional


def max_ssl_context(ca_path: Path | None) -> ssl.SSLContext:
    context = ssl.create_default_context()
    if ca_path and ca_path.exists():
        context.load_verify_locations(cafile=str(ca_path))
    return context


def is_tls_error(exc: BaseException) -> bool:
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, ssl.SSLError):
            return True
        text = str(current)
        if "CERTIFICATE_VERIFY_FAILED" in text or "certificate verify failed" in text:
            return True
        current = current.__cause__ or current.__context__
    return False


def new_http_client(*, verify: Any, timeout: Any, headers: Optional[dict[str, str]] = None) -> Any:
    """SSRF-guarded ``httpx.AsyncClient`` (connect-time IP checks, redirect re-checks)."""
    from gateway.platforms.helpers import platform_http_client

    return platform_http_client(verify=verify, timeout=timeout, headers=headers or {})
