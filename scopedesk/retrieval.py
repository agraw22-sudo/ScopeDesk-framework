"""Workspace-local reference retrieval with an optional loopback embedding service."""
from collections import Counter
from hashlib import sha256
import heapq
import http.client
import json
import math
import re

from .core import require, label


def passages(w):
    # Keep historical policy versions readable, but out of automatic retrieval.
    for row in w.db.execute("""SELECT id,title,content FROM documents WHERE kind<>'policy'
            OR id IN (SELECT document FROM policy_sources) ORDER BY id"""):
        doc, title, content = row
        for start in range(0, len(content), 900):
            text = content[start:start+1100]
            yield {"source": f"D{doc}@{start}", "title": title, "text": text}
            if start + 1100 >= len(content):
                break


def unit(values):
    require(isinstance(values, list) and 1 <= len(values) <= 8192 and
            all(type(x) in (int, float) and math.isfinite(x) for x in values), "Invalid vector")
    norm = math.hypot(*values)
    require(0 < norm < math.inf, "Empty or invalid vector")
    return [x/norm for x in values]


def embed(model, texts, timeout):
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=timeout)
    try:
        conn.request("POST", "/api/embed", json.dumps({"model": model, "input": texts, "truncate": False}),
                     {"Content-Type": "application/json"})
        reply = conn.getresponse()
        require(reply.status == 200, f"Ollama returned HTTP {reply.status}. Check the embedding model.")
        raw = reply.read(4000001)
        require(len(raw) <= 4000000, "Embedding response too large")
        vectors = json.loads(raw)["embeddings"]
        require(isinstance(vectors, list) and len(vectors) == len(texts), "Incomplete embedding response")
        return [unit(v) for v in vectors]
    finally:
        conn.close()


def key(p):
    doc, start = p["source"][1:].split("@")
    digest = sha256((p["title"] + "\n" + p["text"]).encode()).hexdigest()
    return int(doc), int(start), digest


def index(w, model, records):
    model = label(model)
    require(records, "No eligible references to index")
    pending = []
    dims = set()
    for i in range(0, len(records), 8):
        batch = records[i:i+8]
        vectors = embed(model, [p["title"] + "\n" + p["text"] for p in batch], w.config("timeout", 30))
        for p, v in zip(batch, vectors):
            dims.add(len(v))
            require(len(dims) == 1, "Inconsistent embedding dimensions")
            pending.append((*key(p), model, json.dumps(v)))
    with w.db:
        w.db.execute("DELETE FROM passage_vectors")
        w.db.executemany("INSERT INTO passage_vectors(document,start,digest,model,vector) VALUES(?,?,?,?,?)", pending)
        w.event("indexed references")
    return len(pending)


def terms(text):
    return Counter(re.findall(r"\w+", text.casefold()))


def lookup(w, question, semantic=False, limit=5):
    query = terms(label(question))
    require(query and 1 <= limit <= 20, "Enter a search term")
    model = w.db.execute("SELECT model FROM passage_vectors LIMIT 1").fetchone()
    if semantic:
        require(model, "Use index docs first")
        vector = embed(model[0], [question], w.config("timeout", 30))[0]
    def matches():
        for p in passages(w):
            tokens = terms(p["title"] + " " + p["text"])
            common = sum((tokens & query).values())
            score = common / sum(query.values())
            if semantic:
                row = w.db.execute("SELECT vector FROM passage_vectors WHERE document=? AND start=? AND digest=? AND model=?",
                                   (*key(p), model[0])).fetchone()
                require(row, "References changed. Run index docs again.")
                stored = unit(json.loads(row[0]))
                require(len(stored) == len(vector), "Model dimensions changed. Rebuild the index.")
                score = 0.8 * sum(a*b for a,b in zip(stored,vector)) + 0.2 * score
            if score > 0:
                yield dict(p, relevance=round(score, 5))
    return heapq.nlargest(limit, matches(), key=lambda p: p["relevance"])


def audit(answer, records):
    """Only return claims linked to a verbatim passage. Entailment still needs review."""
    sources = {p["source"]: p["text"] for p in records}
    data = json.loads(answer)
    require(isinstance(data, dict) and isinstance(data.get("claims"), list) and len(data["claims"]) <= 10,
            "Expected up to ten source-backed claims")
    accepted, rejected = [], 0
    for row in data["claims"]:
        if not isinstance(row, dict):
            rejected += 1
            continue
        source, quote, claim = (row.get(k) for k in ("source","quote","claim"))
        if (isinstance(source,str) and source in sources and isinstance(quote,str) and
                len(quote.strip()) >= 8 and quote in sources[source] and isinstance(claim,str)
                and claim.strip() and len(claim) <= 2000):
            accepted.append(dict(source=source, quote=quote, claim=claim))
        else:
            rejected += 1
    return {"claims for human review": accepted, "unsupported or malformed entries withheld": rejected,
            "status": "Check interpretation against quotes" if accepted else "Inconclusive"}
