import importlib.util
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from scopedesk.__main__ import Console
from scopedesk.core import Workspace
from scopedesk.recovery import Draft, backup, restore


class Storage(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.app = Console(self.root / "main")
        self.w = self.app.w
        self.addCleanup(self.w.db.close)
        self.addCleanup(self.app.pool.shutdown)

    def test_recovery_persists_and_save_is_atomic(self):
        d = Draft(self.w)
        d.fields["title"] = "Notes"
        d.checkpoint()
        other = Workspace(self.app.path)
        self.addCleanup(other.db.close)
        recovered = Draft(other)
        self.assertEqual(recovered.fields["title"], "Notes")
        recovered.links = "1234"
        with self.assertRaises(ValueError):
            recovered.save()
        self.assertTrue(Draft(self.w).revision)
        recovered.links = ""
        self.assertEqual(recovered.save(), 1)
        self.assertIsNone(Draft(self.w).revision)
        self.assertEqual(self.w.report(1)["title"],"Notes")

    def test_concurrent_editor(self):
        a,b = Draft(self.w),Draft(self.w)
        a.fields["title"] = "First"
        b.fields["title"] = "Second"
        a.checkpoint()
        with self.assertRaises(ValueError):
            b.checkpoint()
        self.assertEqual(Draft(self.w).fields["title"], "First")

    def test_stale_report_preserves_draft(self):
        d = Draft(self.w)
        d.fields["title"] = "Initial"
        key = d.save()
        edited = Draft(self.w,key)
        edited.fields["title"] = "Later"
        edited.checkpoint()
        self.w.review(key, "Candidate", "Reviewer", True)
        with self.assertRaises(ValueError):
            edited.save()
        self.assertTrue(Draft(self.w,key).revision)
        self.assertEqual(self.w.report(key)["status"], "Candidate")

    def test_backup_restore_and_corruption(self):
        src, dest = self.root/"snap", self.root/"restored"
        self.w.setting("marker","saved")
        backup(self.w,src)
        self.w.setting("marker","later")
        restore(src,dest)
        other = Workspace(dest)
        self.addCleanup(other.db.close)
        self.assertEqual(other.config("marker"),"saved")
        with self.assertRaises(FileExistsError):
            restore(src,dest)
        (src/"scope.sqlite3").write_bytes(b"broken")
        with self.assertRaises(ValueError):
            restore(src,self.root/"bad")
        self.assertFalse((self.root/"bad").exists())

    @unittest.skipUnless(hasattr(sqlite3.Connection,"serialize") and importlib.util.find_spec("cryptography"),"Vault extra")
    def test_encrypted_backup(self):
        from scopedesk.vault import Vault
        vault = self.root/"vault"
        vault.mkdir()
        password = "synthetic test password"
        Vault(vault,password,self.w.db).close()
        other = Workspace(vault,password)
        self.addCleanup(other.db.close)
        other.setting("marker","private fixture")
        backup(other,self.root/"copy")
        self.assertFalse((self.root/"copy"/"scope.sqlite3").exists())
        with self.assertRaises(ValueError):
            restore(self.root/"copy",self.root/"restored","wrong password")
        restore(self.root/"copy",self.root/"restored",password)
        final = Workspace(self.root/"restored",password)
        self.addCleanup(final.db.close)
        self.assertEqual(final.config("marker"),"private fixture")

    def test_restart_job(self):
        with patch("builtins.print"):
            self.app.background()
            self.app.pool.shutdown()
            new = Console(self.app.path)
            self.addCleanup(new.w.db.close)
            self.addCleanup(new.pool.shutdown)
            self.assertEqual(new.job_list()[0]["state"],"resume required")
            new.command("resume 1")
            self.assertEqual(new.job.result(5)["entries"],0)
            new.command("collect 1")
            self.assertEqual(new.job_list(),[])

    @unittest.skipUnless(importlib.util.find_spec("textual"),"TUI")
    def test_compare(self):
        from scopedesk.screens import comparison
        with self.w.db:
            self.w.db.execute("INSERT INTO sessions(alias,role) VALUES('one','reader')")
            for i in (1,2):
                self.w.db.execute("INSERT INTO evidence(session,digest,entry,url,method,status) VALUES(1,'sample',?,'https://example.invalid/','GET',?)",(i,200+i))
        result = {r[0]:r[1] for r in comparison(self.w,1,2)}
        self.assertEqual(result["status"],"Different")
        self.assertEqual(result["body_tag"],"Unknown")
        self.assertEqual(result["role"],"Same")


@unittest.skipUnless(importlib.util.find_spec("textual"),"TUI")
class EditorTests(unittest.IsolatedAsyncioTestCase):
    async def test_shortcuts(self):
        from scopedesk.tui import ResearchDesk
        from scopedesk.screens import Editor, Compare
        from textual.widgets import TextArea
        with tempfile.TemporaryDirectory() as directory:
            c = Console(directory)
            try:
                app = ResearchDesk(c)
                async with app.run_test(size=(110,36)) as pilot:
                    await pilot.press("ctrl+n")
                    self.assertIsInstance(app.screen, Editor)
                    await pilot.press("a","b","c","escape")
                    await pilot.pause()
                    self.assertEqual(Draft(c.w).fields["title"], "abc")
                    await pilot.press("ctrl+n")
                    self.assertEqual(app.screen.query_one("#field-0",TextArea).text,"abc")
                    await pilot.press("ctrl+s")
                    await pilot.pause()
                    self.assertEqual(c.w.report(1)["title"],"abc")
                    await pilot.press("ctrl+d")
                    self.assertIsInstance(app.screen,Compare)
                    await pilot.press("escape","f6")
                    self.assertEqual(c.w.config("theme"),"textual-light")
                    await pilot.press("ctrl+p")
                    await pilot.pause()
                    self.assertGreater(len(app.screen_stack),1)
            finally:
                c.pool.shutdown()
                c.w.db.close()


class DesktopTests(unittest.TestCase):
    def test_update_check(self):
        from scopedesk.preferences import updates
        with patch("http.client.HTTPSConnection") as conn:
            response = conn.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b'version = "0.10.0"'
            self.assertTrue(updates()["update available"])
            response.status = 302
            with self.assertRaises(ValueError):
                updates()

    def test_key_precedence(self):
        from scopedesk.advisor import analyze
        with patch.dict("os.environ", {"OPENAI_API_KEY":"fixture"}), patch("scopedesk.advisor.windows_key") as key, \
                patch("http.client.HTTPSConnection") as conn:
            response = conn.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"choices":[{"message":{"content":"ok"}}]}'
            self.assertEqual(analyze("OpenAI","fixture","{}"), "ok")
            key.assert_not_called()

    def test_windows_key_adapter(self):
        from scopedesk import preferences
        from types import ModuleType
        from unittest.mock import Mock
        module = ModuleType("win32ctypes.pywin32")
        module.win32cred = Mock()
        module.pywintypes = Mock()
        module.win32cred.CredRead.return_value = {"CredentialBlob":"fixture".encode("utf-16-le")}
        with patch.dict("sys.modules", {"win32ctypes.pywin32":module}), patch.object(preferences.sys,"platform","win32"):
            preferences.windows_key("Gemini","fixture")
            self.assertEqual(preferences.windows_key("Gemini"),"fixture")
            self.assertEqual(module.win32cred.CredWrite.call_args.args[0]["TargetName"],"ScopeDesk/AI/Gemini")
            with self.assertRaises(ValueError):
                preferences.windows_key("Other")
