"""Local workspace summaries, conversation storage and optional UI features."""
from collections import Counter
import http.client
import json
import sys

from .core import FIELDS, label, require
from . import context

try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table
    from rich.text import Text
except ImportError:
    Console = None


def quality(report):
    completed = sum(bool(report[key].strip()) for key in FIELDS)
    distinct = bool(report["expected"].strip() and report["observed"].strip()
                    and report["expected"].casefold().split() != report["observed"].casefold().split())
    return round(70 * completed / len(FIELDS) + 20 * bool(report["evidence"]) + 10 * distinct)


def metrics(workspace):
    db = workspace.db
    counts = {name: db.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
              for name in ("sessions", "evidence", "inbox", "documents", "conversations")}
    counts["findings"] = [dict(row) for row in db.execute(
        "SELECT status,count(*) AS count FROM findings GROUP BY status")]
    counts["unlinked evidence"] = db.execute(
        "SELECT count(*) FROM evidence e WHERE NOT EXISTS (SELECT 1 FROM links WHERE evidence=e.id)").fetchone()[0]
    return counts


def evidence_summary(rows):
    sizes = Counter()
    statuses = Counter()
    for status, length in rows:
        statuses[str(status)] += 1
        sizes["missing body length" if length is None else "recorded body length"] += 1
    return {"entries": len(rows), "HTTP status": dict(statuses), "coverage": dict(sizes)}


def menu(actions, path, workspace, job):
    if Console is None or not sys.stdout.isatty():
        print("\nScopeDesk 0.9  |  " + ascii(str(path)))
        for i, name in enumerate(actions, 1):
            print(f"{i:2}  {name}")
        return
    console = Console()
    data = metrics(workspace)
    total = sum(row["count"] for row in data["findings"])
    status = "Ready" if job is None else ("Results ready: jobs" if job.done() else "Processing")
    header = Text(f"{total} findings   {data['evidence']} evidence   {data['inbox']} groups   "
                  f"{data['documents']} references   •   {status}", style="bold cyan")
    header.append("\n" + ascii(str(path)), style="dim")
    console.print(Panel(header, title="ScopeDesk  /  0.9", border_style="blue"))
    columns = 3 if console.width >= 112 else 2 if console.width >= 74 else 1
    grid = Table.grid(expand=True, padding=(0, 2))
    for _ in range(columns):
        grid.add_column(ratio=1)
    cells = [Text.assemble((f"{i:02} ", "bold cyan"), name) for i, name in enumerate(actions, 1)]
    height = (len(cells) + columns - 1) // columns
    cells.extend([Text("")] * (height * columns - len(cells)))
    for i in range(height):
        grid.add_row(*cells[i::height])
    console.print(grid)
    console.print("help  •  dashboard  •  jobs  •  chats  •  q to quit", style="dim")


def ollama_models():
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=3)
    try:
        conn.request("GET", "/api/tags")
        response = conn.getresponse()
        require(response.status == 200, "Ollama model list unavailable")
        raw = response.read(256001)
        require(len(raw) <= 256000, "Ollama model list too large")
        models = json.loads(raw)["models"]
        return [label(item["name"]) for item in models]
    finally:
        conn.close()


def cvss_score(vector):
    try:
        from cvss import CVSS3
        from cvss.exceptions import CVSSError
    except ImportError as exc:
        raise ValueError("Install the full extra to calculate CVSS") from exc
    require(vector.startswith("CVSS:3.1/"), "Enter a CVSS 3.1 vector")
    try:
        calculator = CVSS3(vector)
        return {"base score": calculator.scores()[0], "rating": calculator.severities()[0], "vector": vector}
    except CVSSError as exc:
        raise ValueError("Invalid CVSS 3.1 vector") from exc


def save_chat(workspace, item, ids, config, turns):
    with workspace.db:
        row = workspace.db.execute(
            "INSERT INTO conversations(finding, documents, provider, turns) VALUES(?,?,?,?)",
            (item, json.dumps(ids), config["provider"] + "/" + config["model"], json.dumps(turns)))
        workspace.event("saved conversation", row.lastrowid)
        return row.lastrowid


def proposed_report(reply, data):
    proposal = json.loads(reply)
    require(isinstance(proposal, dict) and set(proposal) == set(FIELDS), "Expected all 13 report fields")
    report = data["finding"]
    for field in FIELDS:
        value = proposal[field]
        require(isinstance(value, str), "Expected plain text fields")
        if value:
            label(value)
        if field in ("severity", "CWE", "CVSS justification", "reproduction steps", "impact"):
            require(value == report[field], f"Model changed protected field: {field}")
        if report[field].strip():
            require(value.strip(), f"Model cleared {field}")
    context.check_citations("\n".join(proposal.values()), data)
    return proposal


def prepare_folder(directory, scope, limit, digests):
    """Parse files on a worker. Keep both SQLite connections on their owning threads."""
    import sqlite3
    from .review import folder_preview

    class Preview:
        def __init__(self, db):
            self.db = db

        def config(self, key, default=None):
            return {"scope": scope, "mb": limit}.get(key, default)

    db = sqlite3.connect(":memory:")
    try:
        db.execute("CREATE TABLE imports(digest TEXT PRIMARY KEY)")
        db.executemany("INSERT INTO imports VALUES(?)", digests)
        return folder_preview(Preview(db), directory)
    finally:
        db.close()
