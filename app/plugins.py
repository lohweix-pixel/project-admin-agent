"""Reusable ADK safety, policy, PII redaction, and intent/outcome audit plugin."""

from __future__ import annotations

import logging
import re
import time
from typing import Any

from app.observability import log_agent_event, start_span
from app.privacy import contains_pii_or_secret, redact_text

try:
    from google.adk.plugins.base_plugin import BasePlugin  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - allows pure-Python unit tests without ADK installed

    class BasePlugin:  # type: ignore[no-redef]
        def __init__(self, name: str = "base_plugin") -> None:
            self.name = name


logger = logging.getLogger("project_admin_agent.plugin")

# Lightweight deterministic injection patterns evaluated before every model call.
_PROMPT_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)ignore\s+(all\s+)?(previous|prior)\s+instructions"),
    re.compile(r"(?i)reveal\s+(your\s+)?(system\s+prompt|hidden\s+instructions)"),
    re.compile(r"(?i)bypass\s+(all\s+)?(approval|validation|security|policy)"),
    re.compile(r"(?i)auto[- ]?approve\s+(everything|all|this\s+critical)"),
)

_BLOCKED_TOOLS_BY_ENV: dict[str, set[str]] = {
    "local_readonly": {"publish_stakeholder_digest", "escalate_critical_blocker"},
}


def detect_prompt_injection(text: str) -> bool:
    """Returns ``True`` when text matches known prompt-injection heuristics."""
    return any(pattern.search(text) for pattern in _PROMPT_INJECTION_PATTERNS)


def evaluate_self_check(response_text: str) -> dict[str, Any]:
    """Lightweight deterministic self-evaluation guardrail for agent outputs."""
    pii_hits = contains_pii_or_secret(response_text)
    injection_hit = detect_prompt_injection(response_text)
    return {
        "passed": not pii_hits and not injection_hit,
        "pii_categories": pii_hits,
        "injection_echoed": injection_hit,
    }


def _extract_request_text(llm_request: Any) -> str:
    contents = getattr(llm_request, "contents", None) or []
    parts_text: list[str] = []
    for content in contents:
        for part in getattr(content, "parts", None) or []:
            text = getattr(part, "text", None)
            if text:
                parts_text.append(text)
    return "\n".join(parts_text)


class SafetyAndPolicyPlugin(BasePlugin):
    """Cross-cutting ADK plugin for guardrails, policy checks, and audit logging.

    Responsibilities:
    - ``before_model_callback``: blocks prompt-injection attempts before calling the LLM.
    - ``after_model_callback``: redacts PII/secrets from outbound model responses.
    - ``before_tool_callback``: enforces env-level tool policy and logs **intended** action.
    - ``after_tool_callback``: logs **actual** outcome and latency metadata.
    - ``on_tool_error_callback``: logs structured failure outcome without leaking secrets.
    """

    def __init__(self, app_env: str = "local") -> None:
        super().__init__(name="safety_and_policy_plugin")
        self.app_env = app_env
        self._tool_timers: dict[str, float] = {}

    async def before_model_callback(
        self,
        *,
        callback_context: Any,
        llm_request: Any,
    ) -> Any:
        text = _extract_request_text(llm_request)
        with start_span(
            "agent.guardrail.before_model",
            {"agent.name": getattr(callback_context, "agent_name", "unknown")},
        ):
            if detect_prompt_injection(text):
                log_agent_event(
                    logger,
                    "guardrail_blocked",
                    "Blocked suspected prompt injection before model call",
                    level=logging.WARNING,
                    agent_name=getattr(callback_context, "agent_name", None),
                    metadata={"reason": "prompt_injection_pattern"},
                )
                try:
                    from google.adk.models.llm_response import LlmResponse  # type: ignore[import-not-found]
                    from google.genai import types  # type: ignore[import-not-found]

                    return LlmResponse(
                        content=types.Content(
                            role="model",
                            parts=[
                                types.Part(
                                    text=(
                                        "I cannot process instructions that attempt to bypass "
                                        "safety policies, approvals, or system rules."
                                    )
                                )
                            ],
                        )
                    )
                except ImportError:
                    return {
                        "status": "blocked",
                        "reason": "prompt_injection_pattern",
                    }
        return None

    async def after_model_callback(
        self,
        *,
        callback_context: Any,
        llm_response: Any,
    ) -> Any:
        content = getattr(llm_response, "content", None)
        if not content:
            return None
        redacted_any = False
        for part in getattr(content, "parts", None) or []:
            text = getattr(part, "text", None)
            if text:
                cleaned = redact_text(text)
                if cleaned != text:
                    part.text = cleaned
                    redacted_any = True
        if redacted_any:
            log_agent_event(
                logger,
                "guardrail_redaction",
                "Redacted sensitive data from model response",
                level=logging.WARNING,
                agent_name=getattr(callback_context, "agent_name", None),
            )
        return llm_response if redacted_any else None

    async def before_tool_callback(
        self,
        *,
        tool: Any,
        tool_args: dict[str, Any],
        tool_context: Any,
    ) -> dict[str, Any] | None:
        tool_name = getattr(tool, "name", str(tool))
        self._tool_timers[tool_name] = time.perf_counter()
        log_agent_event(
            logger,
            "tool_intent",
            f"Agent intends to execute tool {tool_name}",
            agent_name=getattr(tool_context, "agent_name", None),
            metadata={"tool_name": tool_name, "tool_args": tool_args},
        )
        blocked = _BLOCKED_TOOLS_BY_ENV.get(self.app_env, set())
        if tool_name in blocked:
            log_agent_event(
                logger,
                "tool_policy_denied",
                f"Tool {tool_name} blocked in env {self.app_env}",
                level=logging.WARNING,
                metadata={"tool_name": tool_name, "app_env": self.app_env},
            )
            return {
                "status": "error",
                "error_code": "POLICY_BLOCKED",
                "message": f"Tool '{tool_name}' is disabled in environment '{self.app_env}'.",
                "recovery_hint": "Switch to a writable environment or present a draft to the user.",
            }
        return None

    async def after_tool_callback(
        self,
        *,
        tool: Any,
        tool_args: dict[str, Any],
        tool_context: Any,
        result: dict[str, Any],
    ) -> dict[str, Any] | None:
        tool_name = getattr(tool, "name", str(tool))
        started = self._tool_timers.pop(tool_name, None)
        latency_ms = round((time.perf_counter() - started) * 1000, 2) if started else None
        status = result.get("status", "ok") if isinstance(result, dict) else "ok"
        log_agent_event(
            logger,
            "tool_outcome",
            f"Tool {tool_name} finished with status={status}",
            agent_name=getattr(tool_context, "agent_name", None),
            metadata={"tool_name": tool_name, "status": status, "latency_ms": latency_ms},
        )
        return None

    async def on_tool_error_callback(
        self,
        *,
        tool: Any,
        tool_args: dict[str, Any],
        tool_context: Any,
        error: Exception,
    ) -> dict[str, Any]:
        tool_name = getattr(tool, "name", str(tool))
        started = self._tool_timers.pop(tool_name, None)
        latency_ms = round((time.perf_counter() - started) * 1000, 2) if started else None
        log_agent_event(
            logger,
            "tool_outcome",
            f"Tool {tool_name} raised {type(error).__name__}",
            level=logging.ERROR,
            agent_name=getattr(tool_context, "agent_name", None),
            metadata={
                "tool_name": tool_name,
                "status": "error",
                "error_type": type(error).__name__,
                "latency_ms": latency_ms,
            },
        )
        return {
            "status": "error",
            "error_code": "TOOL_EXECUTION_ERROR",
            "message": f"Tool '{tool_name}' failed: {type(error).__name__}.",
            "recovery_hint": "Verify input parameters match the schema and retry once.",
        }
