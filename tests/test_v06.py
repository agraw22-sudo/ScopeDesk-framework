import importlib.util
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from scopedesk import advisor, context, diagnostics, integrations, review, search
from scopedesk.__main__ import Console
from scopedesk.core import FIELDS, Workspace
from scopedesk.jobs import Jobs


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app = Console(Path(self.tmp.name) / "work")
        self.w = self.app.w
        self.addCleanup(self.w.db.close)
        self.addCleanup(self.app.pool.shutdown)
        self.w.authorize(dict(program="Local", authorization="Fixture", restrictions="Records only",
                              allow=["https://fixture.invalid/status"], exclude=[], methods=["GET"]))
        session = self.w.session("Account A", "reader")
        with self.w.db:
            self.w.db.execute("INSERT INTO evidence(session,digest,entry,url,method,status) VALUES(?,?,?,?,?,?)",
                              (session, "fixture", 0, "https://fixture.invalid/status", "GET", 200))

    def test_evidence_search_and_injection(self):
        self.assertEqual(len(search.evidence(self.w, 'role:reader status:200 method:get "fixture.invalid"')), 1)
        self.assertEqual(search.evidence(self.w, 'status:403'), [])
        self.assertEqual(search.evidence(self.w, "' OR 1=1 --'"), [])
        for query in ("status:", "status:banana", "id:9999999999999999999999"):
            with self.assertRaises(ValueError):
                search.evidence(self.w, query)

    def test_memory_includes_private_notes(self):
        from scopedesk import history
        data = dict.fromkeys(FIELDS, "")
        data["title"] = "Recorded checkout observation"
        item = self.w.save(data, [])
        context.save(self.w, "workflow", "Checkout", "Documented approval requirement")
        history.remember(self.w, item, self.w.report(item), "Researcher", "checkout private observation")
        matches = search.memory(self.w, "checkout")
        self.assertEqual({r["kind"] for r in matches}, {"finding", "document", "note"})
        note = next(r for r in matches if r["kind"] == "note")
        self.assertIn("private", search.read(self.w, "note", note["id"])["text"])

    def test_policy_revision_and_unchanged_scope(self):
        path = Path(self.tmp.name) / "policy.md"
        path.write_text("Policy one", encoding="utf-8")
        before = self.w.config("scope")
        first = integrations.subscribe(self.w, "local", path, "Rules", "Policy one")
        source = integrations.policies(self.w)[0]
        self.assertFalse(integrations.policy_diff(self.w, source, "Policy one")["changed"])
        self.assertTrue(integrations.policy_diff(self.w, source, "Policy two")["changed"])
        with patch("builtins.input", return_value="no"), patch("builtins.print"):
            path.write_text("Policy two", encoding="utf-8")
            self.app.command("policy sync")
        self.assertEqual(integrations.policies(self.w)[0]["document"], first)
        with patch("builtins.input", return_value="YES"), patch("builtins.print"):
            self.app.command("policy sync")
        self.assertNotEqual(integrations.policies(self.w)[0]["document"], first)
        self.assertEqual(self.w.config("scope"), before)
        self.assertEqual(context.document(self.w, first)["content"], "Policy one")

    def test_placeholder_quality(self):
        data = dict.fromkeys(FIELDS, "TBD")
        data["title"] = "Draft"
        item = self.w.save(data, [])
        self.assertIn("impact", review.check(self.w, item)["placeholder fields"])
        self.assertEqual(self.w.report(item)["status"], "Hypothesis")

    def test_multiple_console_jobs(self):
        with patch("builtins.print"):
            self.app.command("process")
            self.app.command("process")
            self.app.job.result(timeout=2)
            self.assertEqual(len(self.app.tasks.entries), 2)
            self.app.command("collect 1")
            self.assertEqual(len(self.app.tasks.entries), 1)

    def test_doctor_does_not_read_environment(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "private-key"}):
            self.assertNotIn("private-key", json.dumps(diagnostics.check()))


class ProviderTests(unittest.TestCase):
    configs = [dict(provider="OpenAI", model="first", port=8080), dict(provider="Local", model="second", port=8080)]

    def test_transient_fallback_and_provenance(self):
        with patch("scopedesk.advisor.analyze", side_effect=[advisor.ProviderError(503), "reply"]) as analyze:
            answer, provider, failures = advisor.routed(self.configs, packet="Recorded data")
        self.assertEqual(answer, "reply")
        self.assertEqual(provider["model"], "second")
        self.assertEqual(failures[0]["provider"], "OpenAI")
        self.assertEqual(analyze.call_count, 2)

    def test_auth_errors_do_not_fallback(self):
        with patch("scopedesk.advisor.analyze", side_effect=advisor.ProviderError(401)) as analyze:
            with self.assertRaises(advisor.ProviderError):
                advisor.routed(self.configs, packet="Recorded data")
            self.assertEqual(analyze.call_count, 1)

    def test_unapproved_route_not_contacted(self):
        with patch("scopedesk.advisor.analyze", side_effect=OSError("socket unavailable")) as analyze:
            with self.assertRaises(OSError):
                advisor.routed(self.configs[:1], packet="Recorded data")
            self.assertEqual(analyze.call_count, 1)


class JobTests(unittest.TestCase):
    def test_bound_cancel_failure(self):
        jobs = Jobs(limit=2)
        gate, started = threading.Event(), threading.Event()
        def block():
            started.set()
            return gate.wait(2)
        try:
            first = jobs.submit("blocking", block)
            self.assertTrue(started.wait(1))
            second = jobs.submit("queued", lambda: 42)
            with self.assertRaises(ValueError):
                jobs.submit("overflow", lambda: 0)
            jobs.cancel(second)
            gate.set()
            jobs.entries[first]["future"].result(2)
            self.assertTrue(jobs.collect(first))
            failed = jobs.submit("failure", lambda: 1/0)
            with self.assertRaises(ZeroDivisionError):
                jobs.entries[failed]["future"].result(2)
            self.assertEqual(jobs.list()[0]["state"], "failed")
            with self.assertRaises(ZeroDivisionError):
                jobs.collect(failed)
            self.assertEqual(jobs.list(), [])
        finally:
            gate.set()
            jobs.shutdown()


class IntegrationTests(unittest.TestCase):
    def test_public_document_url(self):
        for url in ("http://example.com/policy", "https://127.0.0.1/", "https://docs.internal/", "https://u:p@example.com/", "https://example.com/?token=secret"):
            with self.assertRaises(ValueError):
                integrations.public_url(url)
        self.assertEqual(integrations.public_url("https://example.com/policy.md"), "https://example.com/policy.md")

    def test_firecrawl_contract(self):
        with patch.dict(os.environ, {"FIRECRAWL_API_KEY": "fixture"}), patch("http.client.HTTPSConnection") as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"success":true,"data":{"markdown":"Program rules"}}'
            self.assertEqual(integrations.firecrawl("https://example.com/policy.md"), "Program rules")
            args = connection.return_value.request.call_args.args
            self.assertEqual(args[1], "/v2/scrape")
            self.assertEqual(json.loads(args[2])["formats"], ["markdown"])
            connection.return_value.close.assert_called_once()

    def test_github_owned_only(self):
        with patch("subprocess.run", return_value=Mock(returncode=0, stdout='{"login":"owner"}')) as run:
            with self.assertRaises(ValueError):
                integrations.github_owned("another/repository")
            self.assertEqual(run.call_count, 1)
        info = {"owner": {"login": "owner"}, "full_name": "owner/repository", "default_branch": "main"}
        with patch("subprocess.run", side_effect=[Mock(returncode=0, stdout='{"login":"owner"}'),
                                                 Mock(returncode=0, stdout=json.dumps(info))]):
            self.assertEqual(integrations.github_owned("owner/repository")["default_branch"], "main")


@unittest.skipUnless(importlib.util.find_spec("textual"), "Textual extra")
class TuiTests(unittest.IsolatedAsyncioTestCase):
    async def test_navigation_search_and_console_action(self):
        from scopedesk.tui import ResearchDesk
        from textual.widgets import Input
        with tempfile.TemporaryDirectory() as directory:
            console = Console(directory)
            try:
                data = dict.fromkeys(FIELDS, "")
                data["title"] = "[bold]literal title[/bold]"
                console.w.save(data, [])
                app = ResearchDesk(console)
                async with app.run_test(size=(110, 36)) as pilot:
                    await pilot.pause()
                    await pilot.click("#view-2")
                    await pilot.pause()
                    self.assertEqual(app.view, "Findings")
                    self.assertEqual(app.records[0]["title"], data["title"])
                    app.query_one("#query", Input).value = "absent"
                    await pilot.pause()
                    self.assertEqual(app.records, [])
                    app.query_one("#query", Input).value = ":help"
                    app.query_one("#query", Input).focus()
                    await pilot.press("enter")
                self.assertEqual(app.return_value, "help")
            finally:
                console.pool.shutdown()
                console.w.db.close()
