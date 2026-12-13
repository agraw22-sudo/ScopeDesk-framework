"""Local hash chain. Retain a checkpoint externally to detect complete rewrites."""
import hashlib
import json
from .core import require


def digest(previous,row):
    return hashlib.sha256(json.dumps([previous,*row],separators=(",",":")).encode()).hexdigest()


def append(db,key):
    last = db.execute("SELECT id,hash FROM chain ORDER BY id DESC LIMIT 1").fetchone()
    row = db.execute("SELECT * FROM events WHERE id=?", (key,)).fetchone()
    value = digest(last[1] if last else "",row)
    db.execute("INSERT INTO chain VALUES(?,?)",(key,value))


def verify(db):
    value = ""
    count = 0
    for row in db.execute("SELECT e.*, c.hash FROM events e LEFT JOIN chain c ON c.id=e.id ORDER BY e.id"):
        value = digest(value,row[:-1])
        require(value==row[-1],"Activity history failed verification")
        count += 1
    require(count==db.execute("SELECT count(*) FROM chain").fetchone()[0],"Missing event")
    return {"events":count,"checkpoint":value}


def initialize(db):
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='chain'").fetchone():
            require(not db.execute("SELECT 1 FROM config WHERE k='workspace_owner'").fetchone(),"Missing audit chain")
            db.execute("CREATE TABLE chain(id INTEGER PRIMARY KEY, hash TEXT NOT NULL)")
            for row in db.execute("SELECT id FROM events ORDER BY id"):
                append(db,row[0])
        verify(db)


def guard(w,action,approved):
    permissions = {"owner":{"read","manage","share","schedule","github","reply","email"},
                   "reviewer":{"reply"}}
    require(approved is True and action in permissions.get(w.role,set()),"Permission denied")
    verify(w.db)


def principal():
    import os
    if os.name=="posix":
        return "uid:"+str(os.getuid())
    if os.name=="nt":
        import ctypes
        name = ctypes.create_unicode_buffer(512)
        length = ctypes.c_ulong(len(name))
        require(ctypes.windll.secur32.GetUserNameExW(2,name,ctypes.byref(length)),"Cannot identify Windows user")
        return "win:"+name.value.casefold()
    raise ValueError("Unknown local user")


def owner(w):
    identity = principal()
    with w.db:
        w.db.execute("INSERT OR IGNORE INTO config VALUES('workspace_owner',?)",(json.dumps(identity),))
        require(w.config("workspace_owner")==identity,"Workspace belongs to another local user")
    return "owner"
