"""Secure secret lookup via environment variables or Google Cloud Secret Manager."""

from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)


def get_secret(
    secret_id: str,
    *,
    env_var: str | None = None,
    project_id: str | None = None,
    version: str = "latest",
) -> str | None:
    """Fetches a secret without ever hardcoding credentials in source code.

    Resolution order:
    1. Explicit environment variable (for local dev or Cloud Run secret injection).
    2. Google Cloud Secret Manager when ``project_id`` is provided.

    Args:
        secret_id: Secret Manager secret name.
        env_var: Optional environment variable checked before Secret Manager.
        project_id: Google Cloud project hosting the secret.
        version: Secret version identifier (defaults to ``"latest"``).

    Returns:
        The secret string value, or ``None`` if unavailable.
    """
    if env_var:
        env_value = os.getenv(env_var)
        if env_value:
            return env_value

    resolved_project = project_id or os.getenv("GOOGLE_CLOUD_PROJECT")
    if not resolved_project:
        return None

    try:
        from google.cloud import secretmanager  # type: ignore[import-not-found]

        client = secretmanager.SecretManagerServiceClient()
        name = f"projects/{resolved_project}/secrets/{secret_id}/versions/{version}"
        response = client.access_secret_version(request={"name": name})
        return response.payload.data.decode("utf-8")
    except Exception as exc:
        logger.warning(
            "Unable to fetch secret from Secret Manager",
            extra={
                "event_type": "secret_lookup_failed",
                "metadata": {"secret_id": secret_id, "error_type": type(exc).__name__},
            },
        )
        return None
