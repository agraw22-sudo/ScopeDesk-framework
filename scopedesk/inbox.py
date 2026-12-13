"""Import summary metadata from existing issue reports. Never dereference URLs."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from xml.etree import ElementTree
import re

from . import formats
from .core import DEFAULT_MB, label, require, route


@dataclass
class Batch:
    digest: str
    counts: Counter
    skipped: int


def burp_records(raw):
    # Burp includes an inline element schema. Only UTF-8 input is accepted so
    # an alternate encoding cannot disguise XML entity declarations.
    text = raw.decode("utf-8-sig")
    require("\x00" not in text and not re.search(r"<!ENTITY\b|\b(?:SYSTEM|PUBLIC)\s+['\"]", text, re.I),
            "XML includes an unsupported external reference or entity")
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError as exc:
        raise ValueError("Invalid XML report") from exc
    require(root.tag == "issues", "Choose a Burp issues XML export")
    for issue in root.findall("issue"):
        yield ("Burp", issue.findtext("type"), issue.findtext("name"),
               issue.findtext("host", "") + issue.findtext("path", ""),
               issue.findtext("severity"))


def zap_records(raw):
    doc = json.loads(raw)
    require(isinstance(doc, dict) and isinstance(doc.get("site"), list),
            "Choose a ZAP traditional JSON report")
    for site in doc["site"]:
        for alert in site["alerts"]:
            for instance in alert["instances"]:
                yield ("ZAP", alert.get("pluginid"), alert.get("alert") or alert.get("name"),
                       instance.get("uri"), alert.get("riskcode"))


def preview(workspace, path):
    policy = workspace.config("scope")
    require(policy, "Set up program scope first")
    allowed = set(policy["allow"]) - set(policy["exclude"])
    limit = workspace.config("mb", DEFAULT_MB) * 1024**2
    with Path(path).open("rb") as stream:
        raw = stream.read(limit + 1)
    require(len(raw) <= limit, "Report exceeds workspace file limit")
    parser = {".xml":burp_records, ".json":formats.structured, ".csv":formats.rows,
              ".sarif":formats.structured, ".pdf":formats.pdf,
              ".md":lambda data:formats.text_records(data.decode("utf-8-sig"),"Markdown")}.get(Path(path).suffix.lower())
    require(parser, "Unsupported report file")
    counts = Counter()
    skipped = 0
    levels = {"0": "Information", "1": "Low", "2": "Medium", "3": "High"}
    try:
        for index, (source, rule, title, url, severity) in enumerate(parser(raw)):
            require(index < 50000, "Report exceeds 50,000 entries")
            if not isinstance(url, str) or url not in allowed:
                skipped += 1
                continue
            require(isinstance(rule, (str, int)) and len(str(rule)) <= 80, "Invalid rule ID")
            require(isinstance(title, str) and len(title) <= 300, "Invalid issue title")
            level = levels.get(str(severity), "Unknown") if source == "ZAP" else severity
            if level not in ("High", "Medium", "Low", "Information", "False positive"):
                level = "Unknown"
            counts[(source, formats.clean(label(str(rule))), formats.clean(label(title)), route(url), level)] += 1
    except (AttributeError, KeyError, TypeError, IndexError, RecursionError) as exc:
        raise ValueError("Malformed report structure") from exc
    return Batch(sha256(raw).hexdigest(), counts, skipped)


def commit(workspace, batch):
    return commit_many(workspace, [batch])


def commit_many(workspace, batches):
    db = workspace.db
    added = 0
    with db:
        db.execute("BEGIN IMMEDIATE")
        policy = workspace.config("scope")
        require(policy, "Set up scope first")
        allowed = set(policy["allow"]) - set(policy["exclude"])
        for batch in batches:
            if db.execute("SELECT 1 FROM imports WHERE digest=?", (batch.digest,)).fetchone():
                continue
            for key, count in batch.counts.items():
                require(key[3] in allowed, 'Report outside workspace scope')
                result = db.execute("""INSERT OR IGNORE INTO inbox(source,rule,title,asset,severity)
                                       VALUES(?,?,?,?,?)""", key)
                added += result.rowcount
                issue = db.execute("""SELECT id FROM inbox WHERE source=? AND rule=?
                                      AND title=? AND asset=? AND severity=?""", key).fetchone()[0]
                db.execute("INSERT INTO imports VALUES(?,?,?)", (batch.digest, issue, count))
            if batch.counts:
                workspace.event("imported report summaries")
    return added


def page(workspace, term="", offset=0):
    return [dict(row) for row in workspace.db.execute("""
        SELECT i.*, count(*) AS reports, sum(m.occurrences) AS occurrences
        FROM inbox i JOIN imports m ON m.issue=i.id
        WHERE instr(lower(i.title || ' ' || i.asset || ' ' || i.source || ' ' || i.rule), lower(?))
        GROUP BY i.id ORDER BY i.id DESC LIMIT 25 OFFSET ?""", (term, offset))]


def draft(workspace, issue):
    from .core import FIELDS
    row = workspace.db.execute("SELECT * FROM inbox WHERE id=?", (issue,)).fetchone()
    require(row, "Unknown inbox ID")
    data = dict.fromkeys(FIELDS, "")
    data["title"] = row["title"]
    data["summary"] = f"{row['source']} rule {row['rule']} reported this on {row['asset']}."
    data["limitations"] = f"Imported summary #{issue}. The original report and impact need review."
    return data
