"""Application configuration loaded exclusively from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class AppConfig:
    """Immutable runtime settings for the Project Admin Agent."""

    app_env: str
    gcp_project: str
    gcp_location: str
    use_vertex_ai: bool
    fast_model: str
    reasoning_model: str
    session_backend: str
    session_db_url: str
    project_store_path: str
    agent_engine_id: str
    log_level: str
    otel_service_name: str
    otel_endpoint: str
    enable_telemetry: bool
    digest_webhook_secret_id: str
    compaction_interval: int
    compaction_overlap: int
    reference_date: str


def load_config() -> AppConfig:
    """Loads runtime configuration from environment variables with safe defaults."""
    return AppConfig(
        app_env=os.getenv("APP_ENV", "local"),
        gcp_project=os.getenv("GOOGLE_CLOUD_PROJECT", ""),
        gcp_location=os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1"),
        use_vertex_ai=os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "TRUE").lower() == "true",
        fast_model=os.getenv("FAST_MODEL", "gemini-2.5-flash"),
        reasoning_model=os.getenv("REASONING_MODEL", "gemini-2.5-pro"),
        session_backend=os.getenv("SESSION_BACKEND", "sqlite"),
        session_db_url=os.getenv(
            "SESSION_DB_URL",
            "sqlite+aiosqlite:///./data/runtime/sessions.db",
        ),
        project_store_path=os.getenv(
            "PROJECT_STORE_PATH",
            "./data/runtime/project_atlas.db",
        ),
        agent_engine_id=os.getenv("AGENT_ENGINE_ID", ""),
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        otel_service_name=os.getenv("OTEL_SERVICE_NAME", "project-admin-agent"),
        otel_endpoint=os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", ""),
        enable_telemetry=os.getenv("ENABLE_TELEMETRY", "true").lower() == "true",
        digest_webhook_secret_id=os.getenv(
            "DIGEST_WEBHOOK_SECRET_ID",
            "project-admin-digest-webhook",
        ),
        compaction_interval=int(os.getenv("COMPACTION_INTERVAL", "15")),
        compaction_overlap=int(os.getenv("COMPACTION_OVERLAP", "3")),
        reference_date=os.getenv("REFERENCE_DATE", "2026-12-11"),
    )
