"""MAX (max.ru) platform plugin entry point."""

from typing import Any


def register(ctx: Any) -> None:
    from .max_platform.registration import register as register_max

    register_max(ctx)


__all__ = ["register"]
