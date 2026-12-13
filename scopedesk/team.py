"""Portable review copies, version-bound comments and local alerts."""
import json
from pathlib import Path

from .core import FIELDS, label, read_json, require
from .history import fingerprint


def notify(w, topic, message, signature=None):
    if topic != "Permissions" and topic in w.config("muted",[]):
        return
    w.db.execute("INSERT OR IGNORE INTO alerts(topic,message,signature) VALUES(?,?,?)",
                 (topic,message,signature))


def unread(w):
    return w.db.execute("SELECT count(*) FROM alerts WHERE seen=0").fetchone()[0]


def acknowledge(w, key):
    with w.db:
        require(w.db.execute("UPDATE alerts SET seen=1 WHERE id=?", (key,)).rowcount, "Unknown alert")


def packet(w, key):
    report = w.report(key)
    return {"format":"scopedesk-review-1", "finding":key, "snapshot":fingerprint(report),
            "fields":{field:report[field] for field in FIELDS}, "status":report["status"],
            "evidence_ids":[row["id"] for row in report["evidence"]]}


def write(path, data):
    import os
    with os.fdopen(os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),"w",encoding="utf-8") as stream:
        json.dump(data, stream, indent=2, ensure_ascii=False)


def load(path, kind, password=None):
    data, _ = read_json(path, 512000)
    if password is not None:
        data = crypt(data,password,True)
    require(isinstance(data,dict) and data.get("format") == "scopedesk-"+kind+"-1", "Unexpected file format")
    require(type(data.get("finding")) is int and 0 < data["finding"] < 2**63, "Invalid finding")
    return data


def reply(request, author, message):
    return dict(format="scopedesk-comment-1", finding=request["finding"], snapshot=request["snapshot"],
                author=label(author), message=label(message))


def accept(w, response):
    key = response["finding"]
    data = reply(response, response["author"], response["message"])
    with w.db:
        w.db.execute("BEGIN IMMEDIATE")
        require(data["snapshot"] == fingerprint(w.report(key)), "Draft changed. Request a fresh review.")
        result = w.db.execute("""INSERT OR IGNORE INTO comments(finding,snapshot,author,message)
                              VALUES(?,?,?,?)""", (key,data["snapshot"],data["author"],data["message"]))
        require(result.rowcount, "Comment already recorded")
        notify(w,"Review",f"New comment {result.lastrowid} on finding {key}")
        w.event("added review comment",key)
        return result.lastrowid


def comments(w, finding=None):
    query = "SELECT * FROM comments" + (" WHERE finding=?" if finding else "") + " ORDER BY id DESC LIMIT 100"
    versions = {}
    result = []
    for row in w.db.execute(query, (finding,) if finding else ()):
        key = row["finding"]
        if key not in versions:
            versions[key] = fingerprint(w.report(key))
        result.append(dict(row, current=versions[key]==row["snapshot"]))
    return result


def resolve(w, key):
    with w.db:
        require(w.db.execute("UPDATE comments SET resolved=1 WHERE id=? AND resolved=0",(key,)).rowcount,
                "Unknown or already resolved comment")
        w.event("resolved comment",key)


def remember_version(w,key):
    w.db.execute("INSERT INTO report_history(finding,snapshot) VALUES(?,?)",
                 (key,json.dumps(w.report(key))))


def remind(w,key,due):
    from datetime import date
    day = date.fromisoformat(due)
    w.report(key)
    with w.db:
        w.db.execute("INSERT INTO reminders(finding,due) VALUES(?,?)",(key,day.isoformat()))
        w.event("scheduled reminder",key)


def deliver(w):
    if "Reminders" in w.config("muted",[]):
        return
    with w.db:
        for row in w.db.execute("SELECT * FROM reminders WHERE sent=0 AND due<=date('now')"):
            notify(w,"Reminders",f"Review remediation for report {row['finding']}",f"reminder-{row['id']}")
            w.db.execute("UPDATE reminders SET sent=1 WHERE id=?",(row["id"],))


def crypt(data,password,decrypt=False):
    import base64
    import os
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
        from cryptography.exceptions import InvalidTag
    except ImportError as exc:
        raise ValueError("Install the full extra to exchange protected reviews") from exc
    require(len(password)>=12,"Use at least 12 characters")
    header = b"scopedesk-private-1"
    if decrypt:
        raw = base64.b64decode(data["sealed"],validate=True)
        require(len(raw)>=44,"Damaged review")
        salt,nonce = raw[:16],raw[16:28]
    else:
        salt,nonce = os.urandom(16),os.urandom(12)
    cipher = AESGCM(Scrypt(salt=salt,length=32,n=2**15,r=8,p=1).derive(password.encode()))
    if decrypt:
        try:
            return json.loads(cipher.decrypt(nonce,raw[28:],header))
        except InvalidTag as exc:
            raise ValueError("Incorrect passphrase or damaged review") from exc
    body = cipher.encrypt(nonce,json.dumps(data,ensure_ascii=False).encode(),header)
    return {"sealed":base64.b64encode(salt+nonce+body).decode()}


def email_digest(w,address,approved=False):
    """Only a count leaves the workspace, via the user's configured TLS relay."""
    from .audit import guard
    from email.message import EmailMessage
    import os
    import re
    import smtplib
    import ssl
    guard(w,"email",approved)
    host,user,password = (os.environ.get("SCOPEDESK_SMTP_"+k) for k in ("HOST","USER","PASSWORD"))
    require(host and user and password,"Configure SMTP host, user and password")
    require(address==user and re.fullmatch(r"[\w.+-]+@[\w.-]+",address),"Send to the SMTP account only")
    msg = EmailMessage()
    msg["From"] = msg["To"] = address
    msg["Subject"] = "ScopeDesk notifications"
    msg.set_content(f"{unread(w)} unread notifications. Open ScopeDesk for details.")
    try:
        with smtplib.SMTP_SSL(host,465,timeout=10,context=ssl.create_default_context()) as client:
            client.login(user,password)
            client.send_message(msg)
    except OSError as exc:
        raise ValueError("Email delivery failed") from exc
    with w.db:
        w.event("sent notification count")
