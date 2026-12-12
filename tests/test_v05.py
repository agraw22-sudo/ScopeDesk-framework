from pathlib import Path
import importlib.util
import json
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from scopedesk import desk
from scopedesk.__main__ import Console
from scopedesk.core import FIELDS, Workspace
from scopedesk.output import export
from scopedesk.vault import Vault


class UpgradeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.app = Console(self.root / "plain")
        self.addCleanup(self.app.pool.shutdown)
        self.w = self.app.w
        self.addCleanup(self.w.db.close)
        self.data = {field:"Existing "+field for field in FIELDS}
        self.w.save(self.data, [])

    @unittest.skipUnless(importlib.util.find_spec("cryptography") and hasattr(sqlite3.Connection, "serialize"), "Vault extra")
    def test_vault(self):
        folder = self.root / "private"
        folder.mkdir()
        password = "sample-secret-for-test"
        Vault(folder,password,self.w.db).close()
        with self.assertRaises(ValueError):
            Workspace(folder,"incorrect password")
        reopened = Workspace(folder,password)
        self.addCleanup(reopened.db.close)
        self.assertEqual(reopened.report(1)["title"], self.data["title"])
        reopened.setting("marker","hidden marker")
        with self.assertRaises(sqlite3.OperationalError):
            Workspace(folder,password)
        with patch("scopedesk.vault.os.replace",side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                reopened.setting("marker","lost change")
        self.assertEqual(reopened.config("marker"),"hidden marker")
        reopened.db.close()
        final = Workspace(folder,password)
        self.addCleanup(final.db.close)
        self.assertEqual(final.config("marker"),"hidden marker")
        self.assertFalse((folder / "scope.sqlite3").exists())
        self.assertNotIn(b"hidden marker",(folder / "scope.vault").read_bytes())

    def test_completeness(self):
        self.assertEqual(desk.quality(self.w.report(1)),80)
        self.assertEqual(desk.metrics(self.w)["evidence"],0)

    @unittest.skipUnless(importlib.util.find_spec("cvss"), "CVSS extra")
    def test_calculator(self):
        vector = "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"
        self.assertEqual(desk.cvss_score(vector)["base score"],9.8)
        with self.assertRaises(ValueError):
            desk.cvss_score("CVSS:3.1/AV:N")

    @unittest.skipUnless(importlib.util.find_spec("reportlab"), "PDF extra")
    def test_pdf(self):
        path = self.root / "review.pdf"
        export(self.w.report(1),path)
        self.assertTrue(path.read_bytes().startswith(b"%PDF"))
        with self.assertRaises(FileExistsError):
            export(self.w.report(1),path)

    def test_detection(self):
        with patch("scopedesk.desk.http.client.HTTPConnection") as client:
            reply = client.return_value.getresponse.return_value
            reply.status = 200
            reply.read.return_value = b'{"models":[{"name":"fixture"}]}'
            self.assertEqual(desk.ollama_models(),["fixture"])
            client.assert_called_once_with("127.0.0.1",11434,timeout=3)

    def test_report(self):
        data = {"finding":self.w.report(1), "documents":[{"id":1}]}
        proposed = dict(self.data,summary="A revised summary [D1]")
        self.assertEqual(desk.proposed_report(json.dumps(proposed),data),proposed)
        with self.assertRaises(ValueError):
            desk.proposed_report(json.dumps(dict(proposed,impact="Unsupported")),data)

    def test_history(self):
        self.w.setting("ai",dict(provider="Local",model="fixture",port=8080))
        self.w.setting("save_chats",True)
        with patch("builtins.print"), patch("builtins.input",side_effect=["","YES","More","YES",""]), \
                patch("scopedesk.advisor.analyze",return_value="Test reply"):
            self.app.command("ask Question")
        other = Workspace(self.root / "plain")
        self.addCleanup(other.db.close)
        turns = other.db.execute("SELECT turns FROM conversations").fetchone()[0]
        self.assertEqual(len(json.loads(turns)),2)

    def test_background(self):
        with patch("builtins.print"):
            self.app.command("process")
            self.assertEqual(self.app.job.result(timeout=3)["entries"], 0)
            self.app.command("jobs")
            self.assertIsNone(self.app.job)

    def test_queued_import(self):
        url = "https://example.invalid/status"
        self.w.authorize(dict(program="Example", authorization="Fixture", restrictions="Training",
                              methods=["GET"], allow=[url], exclude=[]))
        alert = dict(pluginid="1", alert="Example", riskcode=1, instances=[dict(uri=url)])
        (self.root / "fixture.json").write_text(json.dumps(dict(site=[dict(alerts=[alert])])))
        with patch("builtins.print"), patch("builtins.input", side_effect=[str(self.root),"YES"]):
            self.app.command("queue folder")
            self.app.job.result(timeout=5)
            self.assertEqual(desk.metrics(self.w)["inbox"], 0)
            self.app.command("jobs")
            self.assertEqual(desk.metrics(self.w)["inbox"], 1)
