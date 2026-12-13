import csv
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from scopedesk import audit, inbox

from scopedesk import integrations, plugins, schedule, team
from scopedesk.__main__ import Console
from scopedesk.core import FIELDS, Workspace
from scopedesk.output import export


class Collaboration(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.c = Console(self.root/"workspace")
        self.w = self.c.w
        self.addCleanup(self.w.db.close)
        self.addCleanup(self.c.pool.shutdown)
        self.fields = dict.fromkeys(FIELDS,"")
        self.fields.update(title="Example",summary="Check the record")
        self.item = self.w.save(self.fields,[])

    @unittest.skipUnless(importlib.util.find_spec("cryptography"),"full")
    def test_file_review(self):
        request, response = self.root/"request.json", self.root/"response.json"
        self.w.setting("private","local-only")
        with patch("scopedesk.__main__.getpass",return_value="review example passphrase"),patch("builtins.print"),patch("builtins.input",side_effect=[
                "1","YES",str(request), str(request),"Reviewer","Needs context","YES",str(response),
                str(response),"YES"]):
            for command in ("review copy","review reply","review import"):
                self.c.command(command)
        self.assertNotIn("local-only",request.read_text())
        self.assertEqual(team.comments(self.w)[0]["message"],"Needs context")
        self.assertEqual(self.w.report(1)["status"],"Hypothesis")
        self.assertEqual(team.unread(self.w),1)
        self.c.command("resolve 1")
        self.c.command("read alert 1")
        self.assertTrue(team.comments(self.w)[0]["resolved"])
        self.assertEqual(team.unread(self.w),0)
        with self.assertRaises(FileExistsError):
            team.write(response,{})

    def test_duplicates_and_stale_feedback(self):
        response = team.reply(team.packet(self.w,1),"A","Hello")
        team.accept(self.w,response)
        with self.assertRaises(ValueError):
            team.accept(self.w,response)
        self.w.save(dict(self.fields,title="Updated"),[],1)
        with self.assertRaisesRegex(ValueError,"changed"):
            team.accept(self.w,dict(response,message="Another comment"))
        self.assertFalse(team.comments(self.w)[0]["current"])
        self.assertEqual(team.unread(self.w),1)

    @unittest.skipUnless(importlib.util.find_spec("cryptography"),"full")
    def test_local_catalog(self):
        with patch("builtins.print"),patch("builtins.input",side_effect=["editorial","2","YES","editorial","YES"]):
            self.c.command("plugin install")
            self.assertTrue(plugins.catalog(self.w)["editorial"]["installed"])
            self.assertEqual(plugins.checklist(self.w,"editorial",self.fields)["missing"],["limitations"])
            self.c.command("plugin remove")
            self.assertFalse(plugins.catalog(self.w)["editorial"]["installed"])

    @unittest.skipUnless(importlib.util.find_spec("cryptography"),"full")
    def test_untrusted_checklists(self):
        for spec in [{"name":"one","fields":["title"],"code":"no"},
                     {"name":"two","fields":["private"]},{"name":"../file","fields":["title"]}]:
            with self.assertRaises(ValueError):
                plugins.verify(spec)
        self.assertIsNone(self.w.config("checklists"))

    def test_exports(self):
        report = dict(self.w.report(1),title="  =1+1",summary='Text, "quoted"\nnext')
        for fmt in ("csv","txt"):
            path = self.root/("sample."+fmt)
            export(report,path)
            with self.assertRaises(FileExistsError):
                export(report,path)
        with (self.root/"sample.csv").open(newline="",encoding="utf-8") as stream:
            rows = dict(csv.reader(stream))
        self.assertEqual(rows["title"],"'  =1+1")
        self.assertEqual(rows["summary"],report["summary"])
        self.assertIn("Hypothesis",(self.root/"sample.txt").read_text())

    def test_scheduled_change(self):
        path = self.root/"rules.txt"
        path.write_text("New terms")
        integrations.subscribe(self.w,"local",path,"Rules","Original")
        schedule.configure(self.w,1,5)
        runner = schedule.Scheduler()
        self.addCleanup(runner.close,self.w)
        for now in (100,401):
            runner.tick(self.w,now)
            runner.pending[1].result(timeout=5)
            runner.tick(self.w,now+1)
        self.assertEqual(team.unread(self.w),1)
        self.assertEqual(schedule.schedules(self.w)[0]["last_result"],"changed")
        self.assertEqual(schedule.schedules(self.w)[0]["content"],"Original")
        self.assertIsNone(self.w.config("scope"))
        schedule.configure(self.w,1,0)
        self.assertEqual(schedule.schedules(self.w),[])

    def test_failed_schedule_and_source_changed_during_fetch(self):
        path = self.root/"missing.txt"
        integrations.subscribe(self.w,"local",path,"Rules","Original")
        schedule.configure(self.w,1,5)
        source = schedule.schedules(self.w)[0]
        self.assertEqual(schedule.fetch(source,10),("failed",None))
        integrations.subscribe(self.w,"local",path,"Rules","New terms")
        schedule.complete(self.w,source,("failed",None),100)
        self.assertEqual(team.unread(self.w),0)

    def test_remote_schedule_declined(self):
        integrations.subscribe(self.w,"firecrawl","https://example.com/policy","Rules","Original")
        with patch("builtins.print"),patch("builtins.input",side_effect=["1","10","no"]),self.assertRaises(ValueError):
            self.c.command("policy schedule")
        self.assertEqual(schedule.schedules(self.w),[])

    def test_job_alerts(self):
        with patch("builtins.print"):
            self.c.command("process")
            self.c.job.result(timeout=5)
            self.c.poll_jobs()
            self.c.poll_jobs()
        self.assertEqual(team.unread(self.w),1)

@unittest.skipUnless(importlib.util.find_spec("textual"),"TUI")
class Views(unittest.IsolatedAsyncioTestCase):
    async def test_views(self):
        from scopedesk.tui import ResearchDesk
        with tempfile.TemporaryDirectory() as folder:
            c = Console(folder)
            try:
                with c.w.db:
                    team.notify(c.w,"Review","A saved alert")
                app = ResearchDesk(c)
                async with app.run_test(size=(110,36)) as pilot:
                    for name in ("Plugins","Schedules","Comments","Notifications"):
                        app.open_view(name)
                        await pilot.pause()
                        self.assertEqual(app.view,name)
                    self.assertEqual(app.records[0]["message"],"A saved alert")
            finally:
                c.pool.shutdown()
                c.w.db.close()


class Security(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.w = Workspace(self.root)
        self.addCleanup(self.w.db.close)
        self.asset = "https://sample.invalid/one"
        self.w.authorize(dict(program="Fixture",authorization="Local",restrictions="Only one",
                              methods=["GET"],allow=[self.asset],exclude=[]))

    @unittest.skipUnless(importlib.util.find_spec("cryptography"),"full")
    def test_signatures_and_revocation(self):
        name = "editorial"
        spec = plugins.CATALOG[name][1]
        with self.assertRaises(ValueError):
            plugins.verify(dict(spec,manifest=dict(spec["manifest"],read=["other"])))
        with self.assertRaises(ValueError):
            plugins.change(self.w,"install",name,False,1)
        for action,version in [("install",1),("update",2),("rollback",1),("revoke",None)]:
            plugins.change(self.w,action,name,True,version)
        with self.assertRaises(ValueError):
            plugins.change(self.w,"install",name,True,1)
        with self.assertRaises(ValueError):
            plugins.checklist(self.w,name,{})

    def test_permissions(self):
        with patch("scopedesk.audit.principal",return_value="different"):
            with self.assertRaises(ValueError):
                Workspace(self.root)
        self.w.role="reviewer"
        with self.assertRaises(ValueError):
            audit.guard(self.w,"manage",True)
        with self.assertRaises(ValueError):
            audit.guard(self.w,"unknown",True)

    def test_history_change(self):
        audit.verify(self.w.db)
        self.w.db.execute("UPDATE events SET action='edited'")
        with self.assertRaises(ValueError):
            audit.verify(self.w.db)
        self.w.db.rollback()

    def test_github(self):
        info = dict(full_name="owner/project",default_branch="main",private=True)
        with patch("scopedesk.integrations.github_owned",return_value=info) as lookup,patch("subprocess.run") as run:
            invoke = integrations.repository_action
            with self.assertRaises(ValueError):
                invoke(self.w,"owner/project","issues",{})
            lookup.assert_not_called()
            with self.assertRaises(ValueError):
                invoke(self.w,"owner/project","draft",dict(head="main",title="Docs"),True)
            run.assert_not_called()
            run.return_value.returncode=0
            run.return_value.stdout='{"number":1}'
            invoke(self.w,"owner/project","draft",dict(head="docs",title="Docs"),True)
            self.assertTrue(json.loads(run.call_args.kwargs["input"])["draft"])
            info["private"]=False
            with self.assertRaises(ValueError):
                invoke(self.w,"owner/project","issue",dict(title="Docs"),True)

    def test_import_profiles(self):
        row = dict(rule="R",title="token: private",asset=self.asset,severity="Low")
        location = {"physicalLocation":{"artifactLocation":{"uri":self.asset}}}
        result = dict(ruleId="R",message={"text":row["title"]},locations=[location])
        examples = {"sample.json":json.dumps(dict(format="scopedesk-summary-1",records=[row])),
                    "sample.md":"## ScopeDesk Report\n"+"\n".join(k+": "+v for k,v in row.items()),
                    "sample.csv":",".join(row)+"\n"+",".join(row.values()),
                    "sample.sarif":json.dumps(dict(version="2.1.0",runs=[dict(results=[result])])),
                    "bom.json":json.dumps(dict(bomFormat="CycloneDX",specVersion="1.5",vulnerabilities=[
                        dict(id="R",description=row["title"],affects=[dict(ref=self.asset)])]))}
        for name,content in examples.items():
            path = self.root/name
            path.write_text(content)
            batch = inbox.preview(self.w,path)
            self.assertEqual(inbox.commit(self.w,batch),1)
            self.assertEqual(inbox.commit(self.w,batch),0)
        self.assertNotIn("private",str(inbox.page(self.w)))

    @unittest.skipUnless(importlib.util.find_spec("reportlab") and importlib.util.find_spec("pypdf"),"full")
    def test_pdf(self):
        from reportlab.pdfgen import canvas
        path = self.root/"fixture.pdf"
        pdf = canvas.Canvas(str(path))
        for i,line in enumerate(["ScopeDesk Report","rule: R","title: Sample","asset: "+self.asset,"severity: Low"]):
            pdf.drawString(40,750-20*i,line)
        pdf.save()
        self.assertEqual(inbox.commit(self.w,inbox.preview(self.w,path)),1)

    def test_mail_and_reminder(self):
        item = self.w.save(dict(dict.fromkeys(FIELDS,""),title="Private report"),[])
        team.remind(self.w,item,"2020-01-01")
        team.deliver(self.w)
        team.deliver(self.w)
        self.assertEqual(team.unread(self.w),1)
        with patch.dict(os.environ,SCOPEDESK_SMTP_HOST="mail.invalid",SCOPEDESK_SMTP_USER="u@mail.invalid",
                        SCOPEDESK_SMTP_PASSWORD="fixture"),patch("smtplib.SMTP_SSL") as relay:
            with self.assertRaises(ValueError):
                team.email_digest(self.w,"u@mail.invalid")
            relay.assert_not_called()
            team.email_digest(self.w,"u@mail.invalid",True)
            msg = relay.return_value.__enter__.return_value.send_message.call_args.args[0]
            self.assertNotIn("Private report",str(msg))

    def test_local_repository_docs(self):
        import base64
        import subprocess
        repo = self.root/"docs"
        subprocess.run(["git","init","-q",str(repo)],check=True)
        (repo/"README.md").write_text("Fixture\npassword: sample")
        subprocess.run(["git","add","README.md"],cwd=repo,check=True)
        blob = subprocess.check_output(["git","show",":README.md"],cwd=repo)
        info = dict(full_name="owner/docs",default_branch="main",private=True)
        with patch("scopedesk.integrations.github_owned",return_value=info),patch("subprocess.run") as run:
            run.return_value.returncode=0
            run.return_value.stdout=json.dumps(dict(encoding="base64",content=base64.b64encode(blob).decode()))
            text=integrations.repository_action(self.w,"owner/docs","docs",{},True)
            self.assertEqual(text,"Fixture\n[redacted]")

    @unittest.skipUnless(importlib.util.find_spec("cryptography"),"full")
    def test_protected_copy(self):
        data = team.crypt({"title":"private"},"longer password")
        with self.assertRaises(ValueError):
            team.crypt(data,"wrong password",True)
        self.assertEqual(team.crypt(data,"longer password",True),{"title":"private"})

    def test_upgrade(self):
        import sqlite3
        path=self.root/"legacy"
        path.mkdir()
        db=sqlite3.connect(path/"scope.sqlite3")
        db.executescript("CREATE TABLE events(id INTEGER PRIMARY KEY, at TEXT, action TEXT, object_id INTEGER);"
                         "INSERT INTO events VALUES(1,'today','example',NULL);")
        db.close()
        w=Workspace(path)
        self.addCleanup(w.db.close)
        self.assertEqual(audit.verify(w.db)["events"],1)

    def test_report_line_endings(self):
        from scopedesk.formats import text_records
        for sep in ("\n","\r\n","\r"):
            block=sep.join(["## ScopeDesk Report","rule: R","title: Sample","asset: "+self.asset,"severity: Low"])
            self.assertEqual(list(text_records(block,"Markdown")),[("Markdown","R","Sample",self.asset,"Low")])
