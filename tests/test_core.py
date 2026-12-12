import contextlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import http.client
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch

from scopedesk import advisor, plugins
from scopedesk.core import FIELDS, Workspace, route
from scopedesk.output import export,render
from scopedesk.rules import compare
from scopedesk.__main__ import Console


class Lab(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Set-Cookie","private-lab-cookie")
        self.end_headers()
        self.wfile.write(b"private-lab-body")

    def do_POST(self):
        packet = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.send_response(200)
        self.end_headers()
        result = {"choices":[{"message":{"content":packet["messages"][-1]["content"]}}]}
        self.wfile.write(json.dumps(result).encode())


class Cases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.w = Workspace(self.root)
        self.addCleanup(self.w.db.close)
        self.url = "https://test.invalid/resource"
        self.policy = {"allow":[self.url],"exclude":[],"methods":["GET"],"program":"Lab",
                       "authorization":"Local owner","restrictions":"Test accounts only"}

    def start(self):
        self.w.authorize(self.policy)
        return self.w.session("account-a","observer")

    def har(self, url=None, method="GET",status=200):
        path = self.root/"record.har"
        path.write_text(json.dumps({"log":{"entries":[{"request":{"url":url or self.url,"method":method,
            "headers":[{"name":"Authorization","value":"secret-never-store"}]},
            "response":{"status":status,"content":{"text":"secret-never-store"}}}]}}))
        return path

    def test_scope(self):
        for suffix in ("?key=x","#token","/../admin","/%2f","//x"):
            with self.subTest(suffix=suffix),self.assertRaises(ValueError):
                route(self.url+suffix)
        self.policy["exclude"]=[self.url]
        s = self.start()
        for url,method in [(self.url,"GET"),(self.url+"s","GET"),(self.url,"POST")]:
            with self.assertRaises(ValueError):
                self.w.capture(s,self.har(url,method),0)

    def test_scope_immutable(self):
        self.start()
        with self.assertRaises(sqlite3.IntegrityError):
            self.w.authorize(self.policy)

    def test_import_limits(self):
        s = self.start()
        path = self.har()
        with self.assertRaises(ValueError):
            self.w.capture(s,path,-1)
        path.write_bytes(b"x"*(1024**2+1))
        self.w.setting("mb",1)
        with self.assertRaises(ValueError):
            self.w.capture(s,path,0)

    def test_findings(self):
        s = self.start()
        e = self.w.capture(s,self.har(),0)
        with self.assertRaises(sqlite3.IntegrityError):
            self.w.capture(s,self.har(),0)
        data = {k:"" for k in FIELDS}
        data["title"] = "Role review"
        item = self.w.save(data,[e])
        with self.assertRaises(ValueError):
            self.w.review(item,"Verified","reviewer",True)
        for status in ["Candidate","Inconclusive","False positive"]:
            self.w.review(item,status,"reviewer",True)
            self.assertEqual(status,self.w.report(item)["status"])
        data = {k:"reviewed "+k for k in FIELDS}
        self.w.save(data,[e],item)
        with self.assertRaises(ValueError):
            self.w.review(item,"Verified","reviewer",False)
        self.w.review(item,"Verified","reviewer",True)
        self.assertEqual(self.w.report(item)["status"],"Verified")
        with self.assertRaises(sqlite3.IntegrityError):
            self.w.save(data,[999],item)
        self.assertEqual(self.w.report(item)["status"],"Verified")
        self.w.save(data,[e],item)
        self.assertEqual(self.w.report(item)["status"],"Hypothesis")
        self.assertEqual(self.w.report(item)["reviewer"],"")

    def test_lab(self):
        server = HTTPServer(("127.0.0.1",0),Lab)
        thread = threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        port = server.server_port
        self.url = f"http://127.0.0.1:{port}/resource"
        self.policy["allow"] = [self.url]
        s = self.start()
        conn = http.client.HTTPConnection("127.0.0.1",port,timeout=3)
        conn.request("GET","/resource")
        response = conn.getresponse()
        body = response.read().decode()
        path = self.har(status=response.status)
        doc = json.loads(path.read_text())
        doc["log"]["entries"][0]["response"].update(content={"text":body},headers=list(response.getheaders()))
        path.write_text(json.dumps(doc))
        conn.close()
        e = self.w.capture(s,path,0)
        item = self.w.save({k:"<script>documented</script>" for k in FIELDS},[e])
        report = self.w.report(item)
        for fmt in ("html","md","json"):
            out = self.root/("review."+fmt)
            export(report,out)
            self.assertNotIn("private-lab",out.read_text())
            with self.assertRaises(FileExistsError):
                export(report,out)
        self.assertNotIn("<script>",render(report,"html"))
        self.assertNotIn("secret-never-store","".join(self.w.db.iterdump()))
        self.assertEqual(plugins.run("status",report)[0]["observations"],[(e,"observer",200)])
        self.assertEqual(advisor.analyze("Local","fixture","summary",port=port),"summary")
        second = Workspace(self.root)
        try:
            self.assertEqual(second.report(item),report)
        finally:
            second.db.close()

    def test_rules(self):
        rules = [{"role":"reader","method":"GET","url":self.url,"expected_status":[200]}]
        rows = [{"id":i,"role":role,"method":"GET","url":self.url,"status":s}
                for i,(role,s) in enumerate([("reader",200),("reader",403),("editor",200)])]
        for n in (1,3):
            self.assertEqual([r["result"] for r in compare(rows,rules,n)],["Matches","Discrepancy","Unmapped"])

    def test_ui(self):
        c = Console(self.root)
        self.addCleanup(c.w.db.close)
        output = io.StringIO()
        with contextlib.redirect_stdout(output),patch("builtins.input",side_effect=["1","q"]):
            c.loop()
        self.assertIn('"findings": []',output.getvalue())

