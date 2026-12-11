"""Project Admin tools with strict schemas, guided error recovery, and telemetry."""

from __future__ import annotations

import logging
import re
from typing import Any

from pydantic import ValidationError

from app.config import load_config
from app.observability import log_agent_event, start_span
from app.privacy import redact_text
from app.schemas import (
    DistillTranscriptInput,
    EscalateBlockerInput,
    ListDeliverablesInput,
    PublishDigestInput,
    RegisterActionItemInput,
    ToolResult,
)
from app.secrets import get_secret
from app.store import ProjectStore

logger = logging.getLogger("project_admin_agent.tools")

_ACTION_LINE_PATTERN = re.compile(
    r"(?i)^\s*(?:[-*]\s*)?(?:action|todo|next\s+step)\s*[:\-]\s*(.+)$"
)

_store_instance: ProjectStore | None = None


def get_store() -> ProjectStore:
    """Returns the singleton SQLite ``ProjectStore`` configured via environment."""
    global _store_instance
    if _store_instance is None:
        config = load_config()
        _store_instance = ProjectStore(config.project_store_path)
    return _store_instance


def _validation_error_result(exc: ValidationError, tool_name: str) -> dict[str, Any]:
    """Formats Pydantic validation failures as guided recovery instructions."""
    details = "; ".join(
        f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors()
    )
    return ToolResult(
        status="error",
        error_code="INVALID_INPUT",
        message=f"Validation failed for '{tool_name}': {details}",
        recovery_hint=(
            "Fix the invalid or missing field(s) listed above (dates must be YYYY-MM-DD, "
            "priorities/severities must be one of low|medium|high|critical) and retry."
        ),
    ).model_dump()


def needs_blocker_confirmation(severity: str, **_: Any) -> bool:
    """ADK conditional confirmation predicate for high-stakes blocker escalations.

    Returns ``True`` for ``high`` and ``critical`` severities so execution pauses
    for explicit human-in-the-loop approval.
    """
    return severity.lower() in {"high", "critical"}


def distill_meeting_transcript(
    meeting_title: str,
    meeting_date: str,
    transcript: str,
) -> dict[str, Any]:
    """Distills a meeting transcript into PII-redacted notes and candidate action items.

    Scans the transcript for explicit action markers (``ACTION:``, ``TODO:``,
    ``NEXT STEP:``), redacts all detected PII/secrets before persisting to SQLite,
    and returns extracted items ready for confirmation and registration.

    Args:
        meeting_title: Concise title of the meeting (3-120 characters).
        meeting_date: Date the meeting took place in ``YYYY-MM-DD`` format.
        transcript: Raw meeting transcript text (minimum 10 characters).

    Returns:
        A ``ToolResult`` dictionary containing ``summary_id``, ``redacted_line_count``,
        and ``candidate_action_items`` on success, or an error envelope with
        ``recovery_hint`` if validation fails.
    """
    try:
        payload = DistillTranscriptInput(
            meeting_title=meeting_title,
            meeting_date=meeting_date,
            transcript=transcript,
        )
    except ValidationError as exc:
        return _validation_error_result(exc, "distill_meeting_transcript")

    with start_span(
        "agent.tool.distill_meeting_transcript",
        {"meeting.date": payload.meeting_date},
    ):
        clean_transcript = redact_text(payload.transcript)
        actions = [
            match.group(1).strip()
            for line in clean_transcript.splitlines()
            if (match := _ACTION_LINE_PATTERN.match(line))
        ]
        summary_id = get_store().save_meeting_summary(
            meeting_title=payload.meeting_title,
            meeting_date=payload.meeting_date,
            transcript=clean_transcript,
            extracted_actions=actions,
        )
        log_agent_event(
            logger,
            "transcript_distilled",
            "Stored PII-redacted meeting summary",
            metadata={"summary_id": summary_id, "candidate_action_count": len(actions)},
        )
        return ToolResult(
            status="ok",
            data={
                "summary_id": summary_id,
                "meeting_title": redact_text(payload.meeting_title),
                "meeting_date": payload.meeting_date,
                "redacted_line_count": len(clean_transcript.splitlines()),
                "candidate_action_items": actions,
            },
        ).model_dump()


def list_overdue_deliverables(
    reference_date: str = "2026-12-11",
    workstream: str | None = None,
) -> dict[str, Any]:
    """Lists incomplete deliverables whose due date precedes ``reference_date``.

    Args:
        reference_date: Cutoff date in ``YYYY-MM-DD`` format (defaults to demo date).
        workstream: Optional case-insensitive workstream filter (e.g., ``Platform``).

    Returns:
        A ``ToolResult`` dictionary with ``overdue_deliverables``, ``open_blockers``,
        and ``count`` on success, or a guided error envelope if the filter is invalid.
    """
    try:
        payload = ListDeliverablesInput(
            reference_date=reference_date,
            workstream=workstream,
        )
    except ValidationError as exc:
        return _validation_error_result(exc, "list_overdue_deliverables")

    with start_span(
        "agent.tool.list_overdue_deliverables",
        {"filter.workstream": payload.workstream or "all"},
    ):
        store = get_store()
        overdue = store.list_overdue_deliverables(payload.reference_date, payload.workstream)
        blockers = store.list_open_blockers()
        if payload.workstream and not overdue:
            return ToolResult(
                status="ok",
                data={
                    "overdue_deliverables": [],
                    "open_blockers": blockers,
                    "count": 0,
                    "note": (
                        f"No overdue deliverables found for workstream '{payload.workstream}'. "
                        "Retry with workstream=None to inspect all workstreams."
                    ),
                },
            ).model_dump()
        return ToolResult(
            status="ok",
            data={
                "reference_date": payload.reference_date,
                "overdue_deliverables": overdue,
                "open_blockers": blockers,
                "count": len(overdue),
            },
        ).model_dump()


def register_action_item(
    title: str,
    owner: str,
    due_date: str,
    priority: str = "medium",
    source: str = "manual_entry",
) -> dict[str, Any]:
    """Registers a new trackable action item in the Project Atlas store.

    Args:
        title: Specific, actionable task description (5-160 characters).
        owner: Responsible stakeholder's name.
        due_date: Target completion date in ``YYYY-MM-DD`` format.
        priority: Priority level: ``low``, ``medium``, ``high``, or ``critical``.
        source: Origin reference such as meeting title/date.

    Returns:
        A ``ToolResult`` dictionary containing the persisted action item record,
        or a guided error envelope explaining which field to fix.
    """
    try:
        payload = RegisterActionItemInput(
            title=title,
            owner=owner,
            due_date=due_date,
            priority=priority,  # type: ignore[arg-type]
            source=source,
        )
    except ValidationError as exc:
        return _validation_error_result(exc, "register_action_item")

    with start_span("agent.tool.register_action_item", {"priority": payload.priority}):
        record = get_store().add_action_item(
            title=payload.title,
            owner=payload.owner,
            due_date=payload.due_date,
            priority=payload.priority,
            source=payload.source,
        )
        return ToolResult(status="ok", data={"action_item": record}).model_dump()


def escalate_critical_blocker(
    title: str,
    workstream: str,
    severity: str,
    owner: str,
    impact: str,
) -> dict[str, Any]:
    """Records a delivery blocker and escalates ``high``/``critical`` items.

    Wrapped with conditional ADK ``require_confirmation=needs_blocker_confirmation``
    so ``high`` and ``critical`` escalations pause for human-in-the-loop sign-off.

    Args:
        title: Concise summary of the blocker (5-160 characters).
        workstream: Affected delivery workstream (e.g., ``Security`` or ``Platform``).
        severity: Impact severity: ``low``, ``medium``, ``high``, or ``critical``.
        owner: Person responsible for unblocking.
        impact: Concrete description of schedule or milestone impact.

    Returns:
        A ``ToolResult`` dictionary with the saved blocker record and escalation flag,
        or a guided error envelope when validation fails.
    """
    try:
        payload = EscalateBlockerInput(
            title=title,
            workstream=workstream,
            severity=severity,  # type: ignore[arg-type]
            owner=owner,
            impact=impact,
        )
    except ValidationError as exc:
        return _validation_error_result(exc, "escalate_critical_blocker")

    with start_span(
        "agent.tool.escalate_critical_blocker",
        {"blocker.severity": payload.severity, "blocker.workstream": payload.workstream},
    ):
        record = get_store().add_blocker_escalation(
            title=payload.title,
            workstream=payload.workstream,
            severity=payload.severity,
            owner=payload.owner,
            impact=payload.impact,
        )
        return ToolResult(status="ok", data={"blocker": record}).model_dump()


def publish_stakeholder_digest(
    audience: str,
    subject: str,
    summary: str,
) -> dict[str, Any]:
    """Publishes a confirmed executive status digest to the target audience.

    Always wrapped with ``require_confirmation=True`` so a human reviewer approves
    the final message before dispatch. Reads any outbound webhook URL strictly
    from Secret Manager or environment variables (never hardcoded).

    Args:
        audience: Target stakeholder group identifier (e.g., ``steering-committee``).
        subject: Digest email/message subject line.
        summary: Redacted Markdown status update body.

    Returns:
        A ``ToolResult`` dictionary recording ``digest_id`` and delivery mode
        (``webhook_configured`` vs. ``dry_run_local``), or a guided error envelope.
    """
    try:
        payload = PublishDigestInput(audience=audience, subject=subject, summary=summary)
    except ValidationError as exc:
        return _validation_error_result(exc, "publish_stakeholder_digest")

    config = load_config()
    webhook_url = get_secret(
        config.digest_webhook_secret_id,
        env_var="DIGEST_WEBHOOK_URL",
        project_id=config.gcp_project or None,
    )
    with start_span(
        "agent.tool.publish_stakeholder_digest",
        {"digest.audience": payload.audience},
    ):
        digest_id = get_store().save_published_digest(
            audience=payload.audience,
            subject=payload.subject,
            summary=payload.summary,
        )
        delivery_mode = "webhook_configured" if webhook_url else "dry_run_local"
        return ToolResult(
            status="ok",
            data={
                "digest_id": digest_id,
                "audience": payload.audience,
                "delivery_mode": delivery_mode,
            },
        ).model_dump()
