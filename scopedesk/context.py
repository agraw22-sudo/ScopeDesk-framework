"""Local reference material for questions and report editing."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from .core import FIELDS, label, require

KINDS = ("policy", "workflow", "roles", "reference", "openapi")
METHODS = {"get", "put", "post", "delete", "options", "head", "patch", "trace"}


def api_summary(doc):
    require(isinstance(doc, dict), "Expected a JSON object")
    version = doc.get("openapi") or doc.get("swagger")
    require(isinstance(version, str) and re.fullmatch(r"3\.\d+\.\d+|2\.0", version),
            "Choose Swagger 2.0 or OpenAPI 3.x JSON")
    info = doc.get("info")
    paths = doc.get("paths")
    require(isinstance(info, dict) and isinstance(paths, dict), "Missing info or paths")
    title = label(info.get("title"))
    counts = Counter()
    summaries = []
    for path, entry in paths.items():
        if not path.startswith("/"):
            continue
        require(isinstance(entry, dict), "Invalid path entry")
        for method, operation in entry.items():
            if method not in METHODS:
                continue
            require(isinstance(operation, dict), "Invalid operation")
            counts[method.upper()] += 1
            summary = operation.get("summary")
            if isinstance(summary, str) and summary.strip() and len(summaries) < 100:
                summaries.append(" ".join(summary.split())[:240])
    return {"title": title, "spec": version, "operations": sum(counts.values()),
            "methods": dict(counts), "first 100 documented summaries": summaries}


def read_document(kind, path):
    require(kind in KINDS, "Choose policy, workflow, roles, reference or openapi")
    with Path(path).open("rb") as stream:
        raw = stream.read(2_000_001)
    require(len(raw) <= 2_000_000, "Document exceeds 2 MB")
    text = raw.decode("utf-8-sig").strip()
    if kind == "openapi":
        text = json.dumps(api_summary(json.loads(text)), ensure_ascii=False, indent=2)
    require(text and len(text) <= 40000 and "\x00" not in text, "Use 1–40,000 characters of plain text")
    return text


def save(workspace, kind, title, content):
    require(kind in KINDS, "Unknown document type")
    title = label(title)
    require(len(title) <= 160, "Use a title under 161 characters")
    digest = sha256((kind + "\0" + content).encode()).hexdigest()
    with workspace.db:
        result = workspace.db.execute(
            "INSERT OR IGNORE INTO documents(kind,title,content,digest) VALUES(?,?,?,?)",
            (kind, title, content, digest))
        if result.rowcount:
            workspace.event("saved reference", result.lastrowid)
        return workspace.db.execute("SELECT id FROM documents WHERE digest=?", (digest,)).fetchone()[0]


def documents(workspace, term=""):
    return [dict(row) for row in workspace.db.execute(
        """SELECT id, kind, title, created FROM documents
           WHERE instr(lower(title || ' ' || kind || ' ' || content),lower(?))
           ORDER BY id DESC LIMIT 100""", (term,))]


def document(workspace, key):
    row = workspace.db.execute("SELECT id,kind,title,content FROM documents WHERE id=?", (key,)).fetchone()
    require(row, "Unknown document ID")
    return dict(row)


def packet(workspace, question, ids, item=None, turns=()):
    require(len(ids) <= 8, "Select up to eight references")
    references = [document(workspace, key) for key in dict.fromkeys(ids)]
    data = {"question": label(question), "documents": references, "recent turns": list(turns)[-3:],
            "workspace counts": {r[0]:r[1] for r in workspace.db.execute(
                "SELECT status,count(*) FROM findings GROUP BY status")}}
    if item is not None:
        data["finding"] = workspace.report(item)
    require(len(json.dumps(data).encode()) <= 48000, "Select fewer documents or shorten the conversation")
    return data


def apply_summary(workspace, item, report, summary):
    data = {key: report[key] for key in FIELDS}
    data["summary"] = label(summary)
    require(data["summary"] != report["summary"], "Summary unchanged")
    workspace.save(data, [e["id"] for e in report["evidence"]], item, snapshot=report)


def check_citations(text, data, *, required=True):
    available = {"D" + str(doc["id"]) for doc in data["documents"]}
    evidence = {"E" + str(entry["id"]) for entry in data.get("finding", {}).get("evidence", [])}
    cited = set(re.findall(r"\[([DE]\d+)\]", text))
    require(cited <= available | evidence, "Reply cites an unknown source ID")
    if not required:
        return
    if evidence:
        require(cited & evidence, "The proposed summary needs an attached evidence citation")
    elif available:
        require(cited & available, "The proposed summary needs a document citation")
