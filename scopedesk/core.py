import base64
import hashlib
import hmac
import secrets
import json
from importlib.resources import files
import os
import re
import sqlite3
from pathlib import Path
from urllib.parse import urlsplit

FIELDS = ("title", "summary", "classification", "CWE", "severity", "CVSS justification",
          "prerequisites", "reproduction steps", "expected", "observed", "impact",
          "remediation", "limitations")
STATES = ("Hypothesis", "Candidate", "Verified", "Inconclusive", "False positive")
METHODS = {"GET", "HEAD", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"}
DEFAULT_MB = 8


def require(ok, message):
    if not ok:
        raise ValueError(message)


def label(value):
    require(isinstance(value, str) and 0 < len(value.strip()) <= 4000
            and all(c.isprintable() or c == "\n" for c in value), "Invalid text field")
    return value.strip()


def route(value):
    require(isinstance(value, str) and value.isascii() and value.isprintable(), "Invalid URL")
    p = urlsplit(value)
    require(p.scheme in ("http", "https") and re.fullmatch(r"[a-z0-9.-]+(:[0-9]+)?", p.netloc)
            and p.hostname and p.port != 0, "Use a lowercase exact host and optional numeric port")
    require(re.fullmatch(r"/[a-zA-Z0-9_./~-]*", p.path) and "//" not in p.path
            and not {".", ".."}.intersection(p.path.split("/")), "Ambiguous or unsupported path")
    require(value == f"{p.scheme}://{p.netloc}{p.path}", "Queries and fragments require manual review")
    return value


def read_json(path, limit):
    with Path(path).open("rb") as stream:
        data = stream.read(limit + 1)
    require(len(data) <= limit, "Input exceeds configured size limit")
    return json.loads(data), hashlib.sha256(data).hexdigest()


def body_metadata(response, key):
    content = response.get("content", {})
    text = content.get("text")
    if not isinstance(text,str):
        return None,None
    if content.get("encoding") == "base64":
        data = base64.b64decode(text,validate=True)
    elif not content.get("encoding"):
        data = text.encode("utf-8")
    else:
        return None,None
    return len(data),hmac.new(key,data,"sha256").hexdigest()


class Workspace:
    def __init__(self, directory, password=None):
        folder = Path(directory)
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = folder / "scope.sqlite3"
        if (folder / "scope.vault").exists():
            from .vault import Vault
            require(password, "This workspace requires a passphrase")
            self.db = Vault(folder, password)
        else:
            require(password is None, "No encrypted workspace found")
            if not path.exists():
                os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))
            self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(files("scopedesk").joinpath("schema.sql").read_text(encoding="utf-8"))

        from . import audit
        try:
            audit.initialize(self.db)
            self.role = audit.owner(self)
        except Exception:
            self.db.close()
            raise
        with self.db:
            self.db.execute("insert or ignore into config values('body_key',?)",
                            (json.dumps(secrets.token_hex(32)),))

    def config(self, key, default=None):
        row = self.db.execute("select v from config where k=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def event(self, action, item=None):
        from . import audit
        key = self.db.execute("insert into events(action,object_id) values(?,?)",(action,item)).lastrowid
        audit.append(self.db,key)

    def setting(self, key, value):
        with self.db:
            self.db.execute("insert or replace into config values(?,?)", (key,json.dumps(value)))
            self.event("updated " + key)

    def authorize(self, policy):
        for key in ("program","authorization","restrictions"):
            label(policy[key])
        for key in ("allow","exclude","methods"):
            require(isinstance(policy[key],list), "Scope fields must be arrays")
        require(policy["allow"] and policy["methods"] and set(policy["methods"]) <= METHODS,
                "Specify exact routes and permitted HTTP methods")
        for url in policy["allow"] + policy["exclude"]:
            route(url)
        with self.db:
            self.db.execute("insert into config values('scope',?)",(json.dumps(policy),))
            self.event("authorized workspace")

    def session(self, alias, role):
        require(self.config("scope"), "Configure scope first")
        with self.db:
            item = self.db.execute("insert into sessions(alias,role) values(?,?)",
                                   (label(alias),label(role))).lastrowid
            self.event("created session", item)
            return item

    def capture(self, session, path, index):
        policy = self.config("scope")
        require(policy and self.db.execute("select 1 from sessions where id=?", (session,)).fetchone(),
                "Select an authorized session")
        har,digest = read_json(path,self.config("mb",DEFAULT_MB)*1024**2)
        entries = har["log"]["entries"]
        require(isinstance(entries,list) and 0 <= index < len(entries), "Invalid HAR entry index")
        entry = entries[index]
        request = entry["request"]
        url, method = route(request["url"]),request["method"]
        require(url in policy["allow"] and url not in policy["exclude"] and method in policy["methods"],
                "Outside configured scope")
        status = entry["response"]["status"]
        require(type(status) is int and 100 <= status <= 599, "Invalid HTTP status")
        size,tag = body_metadata(entry["response"],bytes.fromhex(self.config("body_key")))
        with self.db:
            item = self.db.execute("insert into evidence(session,digest,entry,url,method,status,body_bytes,body_tag) values(?,?,?,?,?,?,?,?)",
                                   (session,digest,index,url,method,status,size,tag)).lastrowid
            self.event("imported evidence",item)
            return item

    def save(self, data, evidence, item=None, snapshot=None, *, draft_revision=None):
        require(set(data) == set(FIELDS) and all(isinstance(v,str) for v in data.values()), "Invalid report fields")
        label(data["title"])
        for v in data.values():
            if v:
                label(v)
        with self.db:
            self.db.execute("begin immediate")
            if draft_revision:
                deleted = self.db.execute("DELETE FROM editor_drafts WHERE slot=? AND revision=?",
                                          (item or 0, draft_revision))
                require(deleted.rowcount, "Another editor changed this draft")
            if snapshot is not None:
                require(self.report(item) == snapshot,"Finding changed; reopen editor")
            if item is None:
                item = self.db.execute("insert into findings(data,status) values(?,?)",
                                       (json.dumps(data),"Hypothesis")).lastrowid
            else:
                require(self.db.execute("update findings set data=?,status='Hypothesis',reviewer='' where id=?",
                                        (json.dumps(data),item)).rowcount, "Unknown finding")
                self.db.execute("delete from links where finding=?", (item,))
            self.db.executemany("insert into links values(?,?)", [(item,i) for i in evidence])
            from .team import remember_version
            remember_version(self,item)
            self.event("saved draft",item)
        return item

    def report(self, item):
        row = self.db.execute("select * from findings where id=?", (item,)).fetchone()
        require(row, "Unknown finding")
        evidence = [dict(r) for r in self.db.execute(
            """select e.*,s.alias,s.role from evidence e join sessions s on e.session=s.id
               join links l on l.evidence=e.id where l.finding=? order by e.id""", (item,))]
        return {**json.loads(row["data"]), "affected assets":sorted({e["url"] for e in evidence}),
                "evidence":evidence, "status":row["status"], "reviewer":row["reviewer"]}

    def review(self,item,status,reviewer,confirmed,snapshot=None):
        require(status in STATES and confirmed, "Explicit reviewer confirmation required")
        with self.db:
            self.db.execute("begin immediate")
            r = self.report(item)
            require(snapshot is None or snapshot == r,"Finding changed; review again")
            if status == "Verified":
                require(r["evidence"] and all(r[k].strip() for k in FIELDS),
                        "Verification needs linked evidence and all report fields")
                require(r["observed"].strip() != r["expected"].strip(),"Describe the discrepancy")
            self.db.execute("update findings set status=?,reviewer=? where id=?",(status,label(reviewer),item))
            self.event("reviewed as " + status,item)
            from .team import notify, remember_version
            remember_version(self,item)
            notify(self,"Status",f"Report {item} moved to {status}")

