"""Recover edits and make consistent workspace snapshots."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
from uuid import uuid4

from .core import FIELDS, require
from .vault import Vault


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024*1024), b""):
            h.update(chunk)
    return h.hexdigest()


def check(db):
    require(db.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "Database integrity check failed")
    require(not db.execute("PRAGMA foreign_key_check").fetchone(), "Broken workspace references")
    names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    require({"config", "evidence", "findings", "sessions", "events"} <= names, "Not a ScopeDesk workspace")


def create_file(dest, name, writer):
    dest = Path(dest)
    dest.mkdir(parents=True, mode=0o700, exist_ok=False)
    path = dest / name
    try:
        path.touch(mode=0o600, exist_ok=False)
        writer(path)
    except BaseException:
        shutil.rmtree(dest, ignore_errors=True)
        raise


def backup(w, dest):
    encrypted = isinstance(w.db, Vault)
    name = "scope.vault" if encrypted else "scope.sqlite3"

    def write(path):
        if encrypted:
            shutil.copyfile(w.db.path, path)
        else:
            with closing(sqlite3.connect(path)) as db:
                w.db.backup(db)
                check(db)
        path.with_name("backup.json").write_text(json.dumps({"file":name, "sha256":digest(path)}), encoding="utf-8")
    create_file(dest, name, write)


def restore(source, dest, password=None):
    source = Path(source)
    manifest = json.loads((source / "backup.json").read_text(encoding="utf-8"))
    name = manifest["file"]
    require(name in ("scope.vault", "scope.sqlite3"), "Unknown backup format")

    def write(path):
        shutil.copyfile(source / name, path)
        require(digest(path) == manifest["sha256"], "Backup checksum mismatch")
        if name == "scope.vault":
            require(password, "Passphrase required")
            db = Vault(path.parent, password)
        else:
            db = sqlite3.connect(path)
        with closing(db):
            check(db)
    create_file(dest, name, write)


class Draft:
    def __init__(self, w, item=None):
        self.w, self.item, self.revision = w, item, None
        row = w.db.execute("SELECT revision,payload FROM editor_drafts WHERE slot=?", (item or 0,)).fetchone()
        if row:
            self.revision = row[0]
            self.original, self.fields, self.links = json.loads(row[1])
        else:
            self.original = w.report(item) if item else None
            report = self.original or {}
            self.fields = {key: report.get(key, "") for key in FIELDS}
            self.links = " ".join(str(e["id"]) for e in report.get("evidence", []))
        self.previous = self.serialize()

    def serialize(self):
        return json.dumps([self.original, self.fields, self.links])

    def checkpoint(self):
        payload = self.serialize()
        if payload == self.previous:
            return
        revision = uuid4().hex
        with self.w.db:
            if self.revision:
                result = self.w.db.execute("""UPDATE editor_drafts SET revision=?,payload=?,changed=CURRENT_TIMESTAMP
                    WHERE slot=? AND revision=?""", (revision,payload,self.item or 0,self.revision))
            else:
                result = self.w.db.execute("INSERT OR IGNORE INTO editor_drafts(slot,revision,payload) VALUES(?,?,?)",
                                           (self.item or 0,revision,payload))
            require(result.rowcount, "Another editor changed this draft. Reopen it.")
        self.previous, self.revision = payload, revision

    def discard(self):
        if self.revision:
            with self.w.db:
                self.w.db.execute("DELETE FROM editor_drafts WHERE slot=? AND revision=?", (self.item or 0,self.revision))

    def save(self):
        keys = list(map(int, self.links.split()))
        require(len(set(keys)) == len(keys), "Duplicate evidence ID")
        for key in keys:
            require(0 < key < 2**63 and self.w.db.execute("SELECT 1 FROM evidence WHERE id=?", (key,)).fetchone(),
                    "Unknown evidence ID")
        self.checkpoint()
        require(self.revision, "Nothing to save")
        return self.w.save(self.fields, keys, self.item, self.original, draft_revision=self.revision)
