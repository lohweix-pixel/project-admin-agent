"""Unit tests for the SQLite project store and PII-safe persistence."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from app.store import ProjectStore


class ProjectStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "atlas.db"
        self.store = ProjectStore(self.db_path)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_seed_loads_overdue_deliverables_and_excludes_completed(self) -> None:
        overdue = self.store.list_overdue_deliverables("2026-12-11")
        ids = [row["id"] for row in overdue]
        self.assertEqual(ids, ["DEL-101", "DEL-102"])

        security_only = self.store.list_overdue_deliverables("2026-12-11", "security")
        self.assertEqual([row["id"] for row in security_only], ["DEL-102"])

    def test_add_action_item_redacts_pii(self) -> None:
        created = self.store.add_action_item(
            title="Follow up with vendor@example.com on SAML config",
            owner="Priya Nair",
            due_date="2026-12-14",
            priority="high",
            source="Call notes 415-555-0199",
        )
        self.assertEqual(created["id"], "ACT-003")
        self.assertNotIn("vendor@example.com", created["title"])
        self.assertNotIn("415-555-0199", created["source"])

    def test_add_blocker_sets_escalated_flag_by_severity(self) -> None:
        low = self.store.add_blocker_escalation(
            title="Minor doc mismatch",
            workstream="Release",
            severity="low",
            owner="Maya Chen",
            impact="No schedule impact; update before cutover.",
        )
        critical = self.store.add_blocker_escalation(
            title="SSO cert expired",
            workstream="Security",
            severity="critical",
            owner="Priya Nair",
            impact="Blocks release gate G2 completely.",
        )
        self.assertFalse(low["escalated"])
        self.assertTrue(critical["escalated"])

    def test_evalset_and_seed_json_are_valid(self) -> None:
        root = Path(__file__).resolve().parents[2]
        eval_cfg = json.loads((root / "tests/eval/eval_config.json").read_text("utf-8"))
        eval_set = json.loads(
            (root / "tests/eval/evalsets/project_admin.evalset.json").read_text("utf-8")
        )
        self.assertIn("criteria", eval_cfg)
        self.assertGreaterEqual(len(eval_set["eval_cases"]), 4)


if __name__ == "__main__":
    unittest.main()
