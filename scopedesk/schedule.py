"""Scheduled reference checks. Only the owner thread touches SQLite."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import time

from . import integrations, team
from .core import require


def configure(w, key, minutes):
    require(0 <= minutes <= 10080 and (minutes == 0 or minutes >= 5), "Choose 5–10080 minutes or zero to stop")
    with w.db:
        require(w.db.execute("SELECT 1 FROM policy_sources WHERE id=?", (key,)).fetchone(),"Unknown source")
        if minutes:
            w.db.execute("INSERT OR REPLACE INTO scheduled_checks(source,minutes,due) VALUES(?,?,0)",(key,minutes))
        else:
            w.db.execute("DELETE FROM scheduled_checks WHERE source=?", (key,))
        w.event("updated policy schedule",key)


def schedules(w):
    return [dict(r) for r in w.db.execute("""SELECT p.*,s.minutes,s.due,s.last_result,s.last_hash,d.content
        FROM scheduled_checks s JOIN policy_sources p ON p.id=s.source
        JOIN documents d ON d.id=p.document ORDER BY s.due,p.id""")]


def fetch(source, timeout):
    try:
        text = integrations.fetch_source(source["kind"],source["origin"],timeout)
        return ("unchanged" if source["content"] == text else "changed",hashlib.sha256(text.encode()).hexdigest())
    except Exception:
        return "failed", None


def complete(w, source, outcome, now):
    result, digest = outcome
    with w.db:
        update = w.db.execute("""UPDATE scheduled_checks SET last_result=?,last_hash=?,due=? WHERE source=?
             AND due=? AND EXISTS(SELECT 1 FROM policy_sources WHERE id=? AND document=?)""",
             (result,digest,now+source["minutes"]*60,source["id"],source["due"],source["id"],source["document"]))
        if not update.rowcount:
            return
        if result != "unchanged" and (result,digest) != (source["last_result"],source["last_hash"]):
            team.notify(w,"Policy",f"Source {source['id']} {result}. Run policy sync to review.")
        w.event("scheduled policy check " + result,source["id"])


class Scheduler:
    def __init__(self):
        self.pool = ThreadPoolExecutor(max_workers=1,thread_name_prefix="policy")
        self.pending = None
        self.next_poll = 0

    def tick(self,w,now=None):
        now = int(time.time()) if now is None else now
        if self.pending:
            source, future = self.pending
            if not future.done():
                return
            complete(w,source,future.result(),now)
            self.pending = None
        if now < self.next_poll:
            return
        self.next_poll = now+5
        for source in schedules(w):
            if source["due"] <= now:
                self.pending = source,self.pool.submit(fetch, source,w.config("timeout",30))
                break

    def close(self,w):
        self.pool.shutdown(wait=True,cancel_futures=True)
        if self.pending:
            source, future = self.pending
            if not future.cancelled():
                complete(w,source,future.result(),int(time.time()))
            self.pending = None
