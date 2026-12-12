import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scopedesk import inbox, review
from scopedesk.core import FIELDS
from scopedesk.__main__ import Console


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.app = Console(self.root / "workspace")
        self.w = self.app.w
        self.addCleanup(self.w.db.close)
        self.url = "https://fixture.invalid/status"
        self.w.authorize(dict(program="Test", authorization="Local", restrictions="Fixture",
                              allow=[self.url], exclude=[], methods=["GET"]))
        self.folder = self.root / "reports"
        self.folder.mkdir()
        alert = dict(pluginid="demo", alert="Example", riskcode=1,
                     instances=[dict(uri=self.url), dict(uri=self.url)])
        self.raw = json.dumps({"site": [{"alerts": [alert]}]})
        for name in ["a.json", "copy.json"]:
            (self.folder / name).write_text(self.raw)
        (self.folder / "broken.json").write_text("{")
        (self.folder / "second.json").write_text(self.raw + " ")

    def test_batch(self):
        results, batches = review.folder_preview(self.w, self.folder)
        self.assertEqual(len(results), 4)
        self.assertEqual(len(batches), 2)
        self.assertEqual(inbox.commit_many(self.w, batches), 1)
        self.assertEqual(inbox.commit_many(self.w, batches), 0)
        self.assertEqual(inbox.page(self.w)[0]["occurrences"], 4)
        self.assertEqual(review.folder_preview(self.w, self.folder)[1], [])

    def test_rollback(self):
        _, batches = review.folder_preview(self.w, self.folder)
        batches[1].counts[("ZAP", "rule", "Example", "https://outside.invalid/", "Low")] = 1
        with self.assertRaises(ValueError):
            inbox.commit_many(self.w, batches)
        self.assertEqual(inbox.page(self.w), [])

    def test_cancel(self):
        with patch("builtins.input", return_value="no"), patch("builtins.print"):
            with self.assertRaisesRegex(ValueError, "Cancelled"):
                self.app.import_folder(self.folder)
        self.assertEqual(inbox.page(self.w), [])

    def test_practice_isolated(self):
        result = review.practice()
        self.assertEqual(result["new groups"], 1)
        self.assertEqual(len(result["review"]["review flags"]), 2)
        self.assertEqual(self.w.db.execute("select count(*) from findings").fetchone()[0], 0)

    def test_check_read_only(self):
        data = dict.fromkeys(FIELDS, "")
        data.update(title="Draft", expected="Page Loads", observed=" page   loads ")
        first = self.w.save(data, [])
        second = self.w.save(data, [])
        result = review.check(self.w, first)
        self.assertEqual(result["similar titles"], [second])
        self.assertEqual(len(result["review flags"]), 2)
        self.assertIn("impact", result["missing"])
        self.assertEqual(self.w.report(first)["status"], "Hypothesis")

    def test_commands_and_export(self):
        data = dict.fromkeys(FIELDS, "")
        data["title"] = "Test draft"
        self.w.save(data, [])
        dest = self.root / "my draft.md"
        with patch("builtins.print"), patch("builtins.input", return_value="no"):
            self.app.command("Check Finding 1")
            with self.assertRaisesRegex(ValueError, "Cancelled"):
                self.app.command("export report 1")
        self.assertFalse(dest.exists())
        with patch("builtins.print"), patch("builtins.input", side_effect=["YES", str(dest)]):
            self.app.command("export 1")
        self.assertIn("Test draft", dest.read_text())
