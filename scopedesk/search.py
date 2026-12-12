"""Search stored records without sending workspace data to a service."""
import shlex

from .core import require


def evidence(workspace, query="", limit=100):
    require(1 <= limit <= 200 and len(query) <= 2000, "Search limit exceeded")
    clauses, values = [], []
    for token in shlex.split(query):
        key, separator, value = token.partition(":")
        column = {"role": "s.role", "account": "s.alias", "method": "e.method",
                  "status": "e.status", "session": "e.session", "id": "e.id"}.get(key)
        if separator and column:
            require(bool(value), "Empty search filter")
            if key in ("status", "session", "id"):
                require(value.isdecimal() and 0 < int(value) < 2**63, "Invalid numeric filter")
                value = int(value)
            clauses.append(column + " = ? COLLATE NOCASE")
            values.append(value)
        else:
            clauses.append("instr(lower(e.url || ' ' || s.alias || ' ' || s.role),lower(?)) > 0")
            values.append(token)
    where = " AND ".join(clauses) or "1"
    return [dict(row) for row in workspace.db.execute(
        "SELECT e.*,s.alias,s.role FROM evidence e JOIN sessions s ON s.id=e.session WHERE "
        + where + " ORDER BY e.id DESC LIMIT ?", (*values, limit))]


def memory(workspace, query="", limit=100):
    require(len(query) <= 2000 and 1 <= limit <= 200, "Search limit exceeded")
    terms = shlex.split(query.casefold())
    sources = (
        ("memory", "SELECT id,title,content AS text,created AS detail FROM memories"),
        ("document", "SELECT id,title,content AS text,kind AS detail FROM documents"),
        ("finding", "SELECT id,json_extract(data,'$.title') AS title,data AS text,status AS detail FROM findings"),
        ("note", "SELECT id,'Finding ' || finding AS title,text,source AS detail FROM notes"),
    )
    results = []
    # SQL filters before materializing content. Every term is a bound parameter.
    for kind, sql in sources:
        clauses = " AND ".join("instr(lower(title || ' ' || text || ' ' || detail),?) > 0" for _ in terms)
        sql = "SELECT * FROM (" + sql + ")" + (" WHERE " + clauses if terms else "")
        for row in workspace.db.execute(sql + " ORDER BY id DESC LIMIT ?", (*terms, limit)):
            title, text = row["title"], row["text"]
            position = min((text.casefold().find(t) for t in terms if t in text.casefold()), default=0)
            score = sum(3 * title.casefold().count(t) + text.casefold().count(t) for t in terms)
            results.append(dict(kind=kind, id=row["id"], title=title, detail=row["detail"],
                                excerpt=text[max(0, position-60):position+240], score=score))
    return sorted(results, key=lambda r: (r["score"], r["id"]), reverse=True)[:limit]


def read(workspace, kind, key):
    tables = {"memory": "memories", "finding": "findings", "document": "documents", "note": "notes"}
    require(kind in tables, "Unknown record type")
    row = workspace.db.execute("SELECT * FROM " + tables[kind] + " WHERE id=?", (int(key),)).fetchone()
    require(row is not None, "Unknown record")
    return dict(row)
