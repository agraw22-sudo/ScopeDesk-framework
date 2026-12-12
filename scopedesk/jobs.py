"""Bounded local tasks. SQLite writes stay on the interface thread."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from .core import require


class Jobs:
    def __init__(self, workers=1, limit=8):
        require(1 <= workers <= 8 and 1 <= limit <= 32, "Invalid job limits")
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="scopedesk")
        self.limit, self.entries, self.next_id = limit, {}, 1

    def submit(self, name, function, *args, job_id=None):
        require(len(self.entries) < self.limit, "Collect or cancel jobs before adding more")
        key = job_id or self.next_id
        require(key not in self.entries, "Job is already active")
        self.next_id = max(key+1, self.next_id)
        self.entries[key] = dict(name=name, created=datetime.now(timezone.utc).isoformat(),
                                 future=self.pool.submit(function, *args))
        return key

    def list(self):
        result = []
        for key, item in self.entries.items():
            future = item["future"]
            state = ("cancelled" if future.cancelled() else "failed" if future.done() and future.exception()
                     else "ready" if future.done() else "running" if future.running() else "queued")
            result.append(dict(id=key, name=item["name"], created=item["created"], state=state))
        return result

    def collect(self, key):
        require(key in self.entries, "Unknown job ID")
        future = self.entries[key]["future"]
        require(future.done(), "Job is still processing")
        del self.entries[key]
        return None if future.cancelled() else future.result()

    def cancel(self, key):
        require(key in self.entries, "Unknown job ID")
        require(self.entries[key]["future"].cancel(), "This job has already started. Collect its result when ready.")
        del self.entries[key]

    def shutdown(self, wait=True):
        self.pool.shutdown(wait=wait, cancel_futures=True)
