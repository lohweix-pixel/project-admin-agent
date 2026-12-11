"""Runner and persistent Session/Memory service factory for local and cloud execution."""

from __future__ import annotations

from pathlib import Path

from google.adk.memory import InMemoryMemoryService
from google.adk.runners import Runner
from google.adk.sessions import DatabaseSessionService, InMemorySessionService

from app.agent import app
from app.config import AppConfig, load_config


def build_session_service(config: AppConfig):
    """Selects a persistent session backend based on ``SESSION_BACKEND``.

    - ``sqlite`` (default): persists conversations locally in SQLite.
    - ``vertex``: uses managed Vertex AI Session Service on Agent Runtime.
    - ``memory``: ephemeral session store for fast isolated unit tests.
    """
    backend = config.session_backend.lower()
    if backend == "vertex":
        from google.adk.sessions import VertexAiSessionService  # type: ignore[import-not-found]

        return VertexAiSessionService(
            project=config.gcp_project,
            location=config.gcp_location,
        )
    if backend == "sqlite":
        if config.session_db_url.startswith("sqlite"):
            raw_path = config.session_db_url.split("///", maxsplit=1)[-1]
            Path(raw_path).parent.mkdir(parents=True, exist_ok=True)
        return DatabaseSessionService(db_url=config.session_db_url)
    return InMemorySessionService()


def build_memory_service(config: AppConfig):
    """Returns a long-term memory backend for cross-session recall."""
    if (
        config.session_backend.lower() == "vertex"
        and config.gcp_project
        and config.agent_engine_id
    ):
        try:
            from google.adk.memory import VertexAiMemoryBankService  # type: ignore[import-not-found]

            return VertexAiMemoryBankService(
                project=config.gcp_project,
                location=config.gcp_location,
                agent_engine_id=config.agent_engine_id,
            )
        except ImportError:
            pass
    return InMemoryMemoryService()


def create_runner(config: AppConfig | None = None) -> Runner:
    """Creates an ADK ``Runner`` wired to persistent session and memory services."""
    resolved = config or load_config()
    return Runner(
        app=app,
        session_service=build_session_service(resolved),
        memory_service=build_memory_service(resolved),
    )
