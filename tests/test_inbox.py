import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scopedesk import inbox, history
from scopedesk.core import Workspace
from scopedesk.__main__ import Console


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.w = Workspace(self.root)
        self.addCleanup(self.w.db.close)
        self.url = "https://demo.invalid/status"
        self.w.authorize(dict(program="Example", authorization="Fixture", restrictions="Only status",
                              methods=["GET"], allow=[self.url, self.url+"2"], exclude=[self.url+"2"]))
        self.xml = self.root / "report.xml"
        self.xml.write_text("""<issues><issue><type>3</type><name>Sample</name>
            <host>https://demo.invalid</host><path>/status</path><severity>Low</severity>
            <request>private-marker</request></issue></issues>""")

    def draft(self):
        inbox.commit(self.w, inbox.preview(self.w, self.xml))
        return self.w.save(inbox.draft(self.w, 1), [])

    def test_repeat_and_privacy(self):
        batch = inbox.preview(self.w, self.xml)
        self.assertEqual(inbox.commit(self.w, batch), 1)
        self.assertEqual(inbox.commit(self.w, batch), 0)
        self.xml.write_text(self.xml.read_text()+" ")
        self.assertEqual(inbox.commit(self.w, inbox.preview(self.w, self.xml)), 0)
        self.assertEqual(inbox.page(self.w, "sample")[0]["reports"], 2)
        self.assertNotIn("private-marker", "".join(self.w.db.iterdump()))

    def test_zap_scope(self):
        path = self.root / "zap.json"
        alert = dict(pluginid="42", alert="Export", riskcode="1",
                     instances=[dict(uri=self.url+s) for s in ("", "", "2", "?x", "3")])
        path.write_text(json.dumps(dict(site=[dict(alerts=[alert])])))
        batch = inbox.preview(self.w, path)
        self.assertEqual(batch.skipped, 3)
        inbox.commit(self.w, batch)
        self.assertEqual(inbox.page(self.w)[0]["occurrences"], 2)

    def test_reject_entities(self):
        self.xml.write_text('<!DOCTYPE issues [<!ENTITY x "test">]><issues/>')
        with self.assertRaises(ValueError):
            inbox.preview(self.w, self.xml)

    def test_private_notes(self):
        item = self.draft()
        report = self.w.report(item)
        self.assertEqual(report["status"], "Hypothesis")
        self.assertEqual(report["evidence"], [])
        history.remember(self.w, item, report, "Researcher", "private")
        self.assertEqual(self.w.report(item), report)
        self.w.review(item, "Candidate", "reviewer", True)
        updated = self.w.report(item)
        self.assertFalse(history.history(self.w, item, updated)[0]["current_version"])
        with self.assertRaises(ValueError):
            history.remember(self.w, item, report, "Researcher", "late")

    def test_cached_review(self):
        self.draft()
        self.w.setting("ai", {"provider":"Local", "model":"demo", "port":8080})
        app = Console(self.root)
        self.addCleanup(app.w.db.close)
        with patch("builtins.print"), patch("builtins.input",side_effect=["1","YES","y","1",""]), \
                patch("scopedesk.advisor.analyze",return_value="review") as request:
            app.analysis()
            app.analysis()
            request.assert_called_once()

    def test_related(self):
        session = self.w.session("demo", "reader")
        path = self.root / "record.har"
        entry = dict(request=dict(url=self.url, method="GET"), response=dict(status=200))
        path.write_text(json.dumps(dict(log=dict(entries=[entry]))))
        evidence = self.w.capture(session, path, 0)
        self.draft()
        a, b = [self.w.save(inbox.draft(self.w, 1), [evidence]) for _ in range(2)]
        self.assertEqual(history.related(self.w, a)[0]["id"], b)
