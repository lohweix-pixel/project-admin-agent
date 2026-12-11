"""Unit tests for PII redaction and structured JSON logging."""

from __future__ import annotations

import json
import logging
import unittest

from app.observability import StructuredJsonFormatter
from app.privacy import contains_pii_or_secret, redact_text, redact_value


class PrivacyAndLoggingTests(unittest.TestCase):
    def test_redact_text_masks_email_phone_ssn_and_keys(self) -> None:
        fake_key = "AIza" + "Sy" + "D" * 28
        fake_bearer = "Bearer " + "x" * 24
        raw = (
            f"Reach owner@example.com or 415-555-0199, SSN 123-45-6789, "
            f"key {fake_key}, {fake_bearer}"
        )
        cleaned = redact_text(raw)
        self.assertNotIn("owner@example.com", cleaned)
        self.assertNotIn("415-555-0199", cleaned)
        self.assertNotIn("123-45-6789", cleaned)
        self.assertNotIn(fake_key, cleaned)
        self.assertNotIn(fake_bearer, cleaned)
        self.assertIn("[REDACTED_EMAIL]", cleaned)
        self.assertIn("[REDACTED_PHONE]", cleaned)
        self.assertIn("[REDACTED_SSN]", cleaned)
        self.assertIn("[REDACTED_API_KEY]", cleaned)
        self.assertIn("[REDACTED_BEARER_TOKEN]", cleaned)

    def test_redact_value_masks_sensitive_dict_keys(self) -> None:
        payload = {
            "api_key": "plain-secret-value",
            "nested": {"note": "email maya.chen@example.com"},
            "safe": "Project Atlas",
        }
        redacted = redact_value(payload)
        self.assertEqual(redacted["api_key"], "[REDACTED_SECRET]")
        self.assertEqual(redacted["nested"]["note"], "email [REDACTED_EMAIL]")
        self.assertEqual(redacted["safe"], "Project Atlas")

    def test_contains_pii_or_secret_detects_categories(self) -> None:
        self.assertEqual(contains_pii_or_secret("All clear on Project Atlas"), [])
        hits = contains_pii_or_secret("Contact priya@example.com")
        self.assertIn("EMAIL", hits)

    def test_structured_json_formatter_emits_redacted_json(self) -> None:
        formatter = StructuredJsonFormatter()
        record = logging.LogRecord(
            name="project_admin_agent.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="Notifying sam.rivera@example.com about blocker",
            args=(),
            exc_info=None,
        )
        record.event_type = "tool_intent"
        record.agent_name = "risk_blocker_analyst"
        record.metadata = {"tool_name": "escalate_critical_blocker", "password": "secret"}

        parsed = json.loads(formatter.format(record))
        self.assertEqual(parsed["event_type"], "tool_intent")
        self.assertEqual(parsed["agent_name"], "risk_blocker_analyst")
        self.assertNotIn("sam.rivera@example.com", parsed["message"])
        self.assertEqual(parsed["metadata"]["password"], "[REDACTED_SECRET]")


if __name__ == "__main__":
    unittest.main()
