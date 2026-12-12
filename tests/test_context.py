import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scopedesk import context, history
from scopedesk.core import FIELDS, Workspace
from scopedesk.__main__ import Console


class ContextTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.app = Console(self.folder)
        self.w = self.app.w
        self.addCleanup(self.w.db.close)
        self.w.setting("ai", {"provider": "Local", "model": "demo", "port": 8080})
        self.doc = context.save(self.w, "workflow", "Publishing", "An editor approves changes.")
        self.item = self.w.save(dict.fromkeys(FIELDS, "Original"), [])

    def test_versions_and_private_values(self):
        for version in [{"openapi": "3.1.0"}, {"swagger": "2.0"}]:
            data = {**version, "info": {"title": "Example"}, "servers": [{"url": "hidden"}],
                    "paths": {"/hidden": {"get": {"summary": "Read status", "example": "hidden"}},
                              "/other": {"$ref": "https://hidden.invalid"}}}
            result = context.api_summary(data)
            self.assertEqual(result["methods"], {"GET": 1})
            self.assertNotIn("hidden", json.dumps(result))

    def test_invalid_doc(self):
        with self.assertRaises(ValueError):
            context.api_summary({"openapi": "3.1.0", "paths": []})

    def test_persistence_and_duplicate(self):
        other = Workspace(self.folder)
        self.addCleanup(other.db.close)
        self.assertEqual(context.save(other, "workflow", "Other", "An editor approves changes."), self.doc)
        self.assertEqual(len(context.documents(other, "editor")), 1)

    def test_packet_isolation(self):
        report = self.w.report(self.item)
        history.remember(self.w, self.item, report, "Researcher", "secret-marker")
        context.save(self.w, "roles", "Other", "secret-marker")
        data = context.packet(self.w, "Question", [self.doc], self.item)
        self.assertNotIn("secret-marker", json.dumps(data))
        with self.assertRaises(ValueError):
            context.check_citations("[D99]", data)
        with self.assertRaises(ValueError):
            context.check_citations("No citation", data)

    def test_stale_summary(self):
        old = self.w.report(self.item)
        self.w.review(self.item, "Candidate", "demo", True)
        with self.assertRaises(ValueError):
            context.apply_summary(self.w, self.item, old, "Late reply")
        self.assertEqual(self.w.report(self.item)["status"], "Candidate")

    def test_draft_approval(self):
        self.w.review(self.item, "Candidate", "demo", True)
        with patch("builtins.print"), patch("scopedesk.advisor.analyze", return_value="Summary [D1]"):
            with patch("builtins.input", side_effect=["1", "YES", "no"]), self.assertRaises(ValueError):
                self.app.command("draft 1")
            self.assertEqual(self.w.report(1)["summary"], "Original")
            with patch("builtins.input", side_effect=["1", "YES", "YES"]):
                self.app.command("draft 1")
        result = self.w.report(1)
        self.assertEqual(result["status"], "Hypothesis")
        self.assertEqual(result["summary"], "Summary [D1]")
        self.assertEqual(result["impact"], "Original")

    def test_follow_up(self):
        with patch("builtins.print"), patch("builtins.input", side_effect=["", "1", "YES", "Explain", "YES", ""]), \
                patch("scopedesk.advisor.analyze", return_value="An editor [D1]") as model:
            self.app.command("ask Who approves?")
            data = json.loads(model.call_args.kwargs["packet"])
            self.assertEqual(data["recent turns"][0]["question"], "Who approves?")
            self.assertEqual(model.call_count, 2)

    def test_no_send_on_cancel(self):
        with patch("builtins.print"), patch("builtins.input", side_effect=["", "1", "no"]), \
                patch("scopedesk.advisor.analyze") as model, self.assertRaises(ValueError):
            self.app.command("ask Summarize")
        model.assert_not_called()
