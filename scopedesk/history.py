"""Workspace-local notes, tied to the exact version of a finding."""
from hashlib import sha256
import json

from .core import label, require


def fingerprint(report):
    return sha256(json.dumps(report, sort_keys=True).encode()).hexdigest()


def remember(workspace, item, report, source, text):
    require(isinstance(text, str) and 0 < len(text.strip()) <= 32000, "Note must be 1-32,000 characters")
    with workspace.db:
        workspace.db.execute("BEGIN IMMEDIATE")
        require(workspace.report(item) == report, "Draft changed. Reopen it before adding a note.")
        workspace.db.execute("INSERT INTO notes(finding,source,snapshot,text) VALUES(?,?,?,?)",
                             (item, label(source), fingerprint(report), text.strip()))
        workspace.event("saved private note", item)


def history(workspace, item, report, source=None):
    sql = """SELECT created, source, text, snapshot=? AS current_version
             FROM notes WHERE finding=?"""
    params = [fingerprint(report), item]
    if source:
        sql += " AND source=? AND snapshot=?"
        params.extend([source, params[0]])
    return [dict(row) for row in workspace.db.execute(sql + " ORDER BY id DESC LIMIT 20", params)]


def related(workspace, item):
    return [dict(row) for row in workspace.db.execute("""
        SELECT f.id, json_extract(f.data,'$.title') AS title, f.status, count(*) AS shared_entries
        FROM links a JOIN links b ON a.evidence=b.evidence
        JOIN findings f ON f.id=b.finding
        WHERE a.finding=? AND b.finding<>a.finding
        GROUP BY f.id ORDER BY shared_entries DESC, f.id LIMIT 20""", (item,))]
