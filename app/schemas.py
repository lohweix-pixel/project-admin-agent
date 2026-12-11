"""Explicit Pydantic v2 input/output JSON schemas for all tools and workflows."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

Priority = Literal["low", "medium", "high", "critical"]
DeliverableStatus = Literal["not_started", "in_progress", "blocked", "completed"]


class DistillTranscriptInput(BaseModel):
    """Validated input schema for meeting transcript distillation."""

    meeting_title: str = Field(min_length=3, max_length=120, description="Short meeting title.")
    meeting_date: str = Field(
        pattern=r"^\d{4}-\d{2}-\d{2}$",
        description="Meeting date in YYYY-MM-DD format.",
    )
    transcript: str = Field(
        min_length=10,
        max_length=20000,
        description="Raw meeting transcript text (PII is redacted before storage).",
    )


class ListDeliverablesInput(BaseModel):
    """Validated filter options for deliverable lookup."""

    reference_date: str = Field(
        default="2026-12-11",
        pattern=r"^\d{4}-\d{2}-\d{2}$",
        description="Date used to determine whether a deliverable is overdue (YYYY-MM-DD).",
    )
    workstream: str | None = Field(
        default=None,
        max_length=60,
        description="Optional workstream filter (e.g., Platform, Security, Quality).",
    )


class RegisterActionItemInput(BaseModel):
    """Validated input schema for registering a new project action item."""

    title: str = Field(min_length=5, max_length=160, description="Actionable task description.")
    owner: str = Field(min_length=2, max_length=80, description="Responsible person's name.")
    due_date: str = Field(
        pattern=r"^\d{4}-\d{2}-\d{2}$",
        description="Target due date in YYYY-MM-DD format.",
    )
    priority: Priority = Field(default="medium", description="Task priority level.")
    source: str = Field(
        default="manual_entry",
        max_length=120,
        description="Source meeting or document reference.",
    )

    @field_validator("title", "owner")
    @classmethod
    def _strip_whitespace(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be blank.")
        return cleaned


class EscalateBlockerInput(BaseModel):
    """Validated input schema for creating or escalating a delivery blocker."""

    title: str = Field(min_length=5, max_length=160, description="Concise blocker summary.")
    workstream: str = Field(min_length=2, max_length=60, description="Affected workstream.")
    severity: Priority = Field(description="Impact severity level.")
    owner: str = Field(min_length=2, max_length=80, description="Blocker owner.")
    impact: str = Field(min_length=10, max_length=400, description="Schedule or milestone impact.")


class PublishDigestInput(BaseModel):
    """Validated input schema for publishing a weekly stakeholder digest."""

    audience: str = Field(
        min_length=3,
        max_length=120,
        description="Target audience group (e.g., steering-committee).",
    )
    subject: str = Field(min_length=5, max_length=140, description="Digest subject line.")
    summary: str = Field(min_length=20, max_length=5000, description="Markdown digest body.")


class ToolResult(BaseModel):
    """Standardized response envelope returned by every tool."""

    status: Literal["ok", "error"]
    data: dict[str, Any] = Field(default_factory=dict)
    error_code: str | None = None
    message: str | None = None
    recovery_hint: str | None = None
