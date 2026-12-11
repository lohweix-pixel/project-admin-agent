"""Asynchronous, PII-redacted memory consolidation to avoid blocking user turns."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from app.observability import log_agent_event, start_span
from app.privacy import redact_value

logger = logging.getLogger("project_admin_agent.memory")

# Strong references prevent background tasks from being garbage-collected early.
_BACKGROUND_TASKS: set[asyncio.Task[Any]] = set()


async def _consolidate_session_memory(callback_context: Any) -> None:
    """Sends session events to the configured MemoryService in the background."""
    with start_span(
        "agent.memory.consolidate",
        {"agent.name": getattr(callback_context, "agent_name", "unknown")},
    ):
        try:
            await callback_context.add_session_to_memory()
            log_agent_event(
                logger,
                "memory_consolidation_outcome",
                "Session consolidated into long-term memory",
                agent_name=getattr(callback_context, "agent_name", None),
                metadata={"status": "ok"},
            )
        except Exception as exc:
            log_agent_event(
                logger,
                "memory_consolidation_outcome",
                "Background memory consolidation failed",
                level=logging.WARNING,
                agent_name=getattr(callback_context, "agent_name", None),
                metadata=redact_value({"status": "error", "error_type": type(exc).__name__}),
            )


def schedule_memory_consolidation(callback_context: Any) -> asyncio.Task[Any] | None:
    """Schedules non-blocking memory consolidation on the active event loop.

    If no running event loop exists (e.g., synchronous unit tests), returns ``None``
    safely rather than crashing.
    """
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return None

    log_agent_event(
        logger,
        "memory_consolidation_intent",
        "Scheduling background session memory consolidation",
        agent_name=getattr(callback_context, "agent_name", None),
        metadata={"mode": "async_background_task"},
    )
    task = loop.create_task(_consolidate_session_memory(callback_context))
    _BACKGROUND_TASKS.add(task)
    task.add_done_callback(_BACKGROUND_TASKS.discard)
    return task


async def after_agent_memory_callback(callback_context: Any) -> None:
    """ADK ``after_agent_callback`` hook that triggers async memory consolidation."""
    schedule_memory_consolidation(callback_context)
    return None
