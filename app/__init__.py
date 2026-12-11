"""Synthetic Project Admin & Delivery Coordinator Agent package."""

from __future__ import annotations

from typing import Any

__all__ = ["app", "root_agent"]


def __getattr__(name: str) -> Any:
    """Lazily exposes ADK ``app`` and ``root_agent`` so utility modules stay lightweight."""
    if name in {"app", "root_agent"}:
        from app import agent

        return getattr(agent, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
