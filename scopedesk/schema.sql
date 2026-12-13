PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS config(k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(id INTEGER PRIMARY KEY, alias TEXT NOT NULL, role TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS evidence(id INTEGER PRIMARY KEY, session INTEGER NOT NULL REFERENCES sessions, digest TEXT NOT NULL, entry INTEGER NOT NULL, url TEXT NOT NULL, method TEXT NOT NULL,status INTEGER NOT NULL, body_bytes INTEGER, body_tag TEXT, UNIQUE(digest,entry));
CREATE TABLE IF NOT EXISTS findings(id INTEGER PRIMARY KEY, data TEXT NOT NULL, status TEXT NOT NULL, reviewer TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS links(finding INTEGER REFERENCES findings, evidence INTEGER REFERENCES evidence, PRIMARY KEY(finding,evidence));
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, at TEXT DEFAULT CURRENT_TIMESTAMP, action TEXT NOT NULL, object_id INTEGER);


CREATE TABLE IF NOT EXISTS inbox(
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    rule TEXT NOT NULL,
    title TEXT NOT NULL,
    asset TEXT NOT NULL,
    severity TEXT NOT NULL,
    UNIQUE(source, rule, title, asset, severity)
);
CREATE TABLE IF NOT EXISTS imports(
    digest TEXT NOT NULL,
    issue INTEGER REFERENCES inbox(id),
    occurrences INTEGER NOT NULL,
    PRIMARY KEY(digest, issue)
);
CREATE INDEX IF NOT EXISTS imports_by_issue ON imports(issue);
CREATE TABLE IF NOT EXISTS notes(
    id INTEGER PRIMARY KEY,
    finding INTEGER NOT NULL REFERENCES findings(id),
    created TEXT DEFAULT CURRENT_TIMESTAMP,
    source TEXT NOT NULL,
    snapshot TEXT NOT NULL,
    text TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS notes_by_finding ON notes(finding, snapshot, source);
CREATE INDEX IF NOT EXISTS links_by_evidence ON links(evidence);

CREATE TABLE IF NOT EXISTS documents(
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    digest TEXT UNIQUE NOT NULL,
    created TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS conversations(
    id INTEGER PRIMARY KEY,
    created TEXT DEFAULT CURRENT_TIMESTAMP,
    finding INTEGER REFERENCES findings(id),
    documents TEXT NOT NULL,
    provider TEXT NOT NULL,
    turns TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS evidence_status ON evidence(status,id);
CREATE INDEX IF NOT EXISTS evidence_session ON evidence(session,id);
CREATE INDEX IF NOT EXISTS evidence_method ON evidence(method,id);
CREATE INDEX IF NOT EXISTS sessions_role ON sessions(role,id);
CREATE TABLE IF NOT EXISTS policy_sources(
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    origin TEXT NOT NULL,
    title TEXT NOT NULL,
    document INTEGER NOT NULL REFERENCES documents(id),
    checked TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(kind, origin)
);

CREATE TABLE IF NOT EXISTS passage_vectors(
    document INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    start INTEGER NOT NULL, model TEXT NOT NULL, digest TEXT NOT NULL, vector TEXT NOT NULL,
    PRIMARY KEY(document,start,model)
);
CREATE TABLE IF NOT EXISTS ai_runs(
    id INTEGER PRIMARY KEY, created TEXT DEFAULT CURRENT_TIMESTAMP,
    provider TEXT NOT NULL, model TEXT NOT NULL, task TEXT NOT NULL,
    elapsed_ms INTEGER NOT NULL, prompt_tokens INTEGER, completion_tokens INTEGER,
    cost_usd REAL, fallbacks INTEGER NOT NULL, citations TEXT,
    rating INTEGER CHECK(rating IN (0,1)), confidence INTEGER CHECK(confidence BETWEEN 0 AND 100)
);

CREATE TABLE IF NOT EXISTS memories(
    id INTEGER PRIMARY KEY, created TEXT DEFAULT CURRENT_TIMESTAMP,
    title TEXT NOT NULL, content TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS editor_drafts(
    slot INTEGER PRIMARY KEY, revision TEXT NOT NULL, payload TEXT NOT NULL,
    changed TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS pending_jobs(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL, folder TEXT, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS alerts(
 id INTEGER PRIMARY KEY, created TEXT DEFAULT CURRENT_TIMESTAMP,
 topic TEXT NOT NULL, message TEXT NOT NULL, seen INTEGER NOT NULL DEFAULT 0,
 signature TEXT UNIQUE
);
CREATE TABLE IF NOT EXISTS comments(
 id INTEGER PRIMARY KEY, created TEXT DEFAULT CURRENT_TIMESTAMP,
 finding INTEGER NOT NULL REFERENCES findings(id), snapshot TEXT NOT NULL,
 author TEXT NOT NULL, message TEXT NOT NULL, resolved INTEGER NOT NULL DEFAULT 0,
 UNIQUE(finding,snapshot,author,message)
);
CREATE TABLE IF NOT EXISTS scheduled_checks(
 source INTEGER PRIMARY KEY REFERENCES policy_sources(id),
 minutes INTEGER NOT NULL CHECK(minutes BETWEEN 5 AND 10080),
 due INTEGER NOT NULL, last_result TEXT, last_hash TEXT
);
CREATE TABLE IF NOT EXISTS report_history(
 id INTEGER PRIMARY KEY, finding INTEGER REFERENCES findings(id), created TEXT DEFAULT CURRENT_TIMESTAMP,
 snapshot TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reminders(
 id INTEGER PRIMARY KEY, finding INTEGER REFERENCES findings(id), due TEXT NOT NULL, sent INTEGER DEFAULT 0
);
