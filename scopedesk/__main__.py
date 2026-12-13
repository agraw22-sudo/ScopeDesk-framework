import argparse
import time
from . import retrieval, usage, recovery, preferences
from getpass import getpass
import http.client
import json
import sqlite3
import re
from pathlib import Path

from . import __version__, advisor, context, desk, diagnostics, history, inbox, integrations, plugins, review, search
from .jobs import Jobs
from . import schedule, team, audit
from .core import DEFAULT_MB, FIELDS, STATES, Workspace, label, read_json, require
from .output import export
from .rules import compare


def show(obj):
    print(json.dumps(obj, indent=2, ensure_ascii=True))


def ask(prompt):
    return input(prompt + " > ").strip()


def ask_path(prompt):
    value = ask(prompt)
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        value = value[1:-1]
    require(value.strip(), "Enter a file or folder path")
    return Path(value).expanduser()


def number(prompt):
    return int(ask(prompt))


def confirm(prompt):
    require(ask(prompt + " [type YES]") == "YES","Cancelled")
    return True


def open_workspace(path):
    password = getpass("Vault passphrase: ") if (path / "scope.vault").exists() else None
    return Workspace(path, password)


class Console:
    def __init__(self,path):
        self.path = Path(path).expanduser().absolute()
        self.w = open_workspace(self.path)
        team.deliver(self.w)
        self.tasks = Jobs(workers=self.w.config("workers", 1))
        self.pool = self.tasks
        self.reported = set()
        self.last_provider = None

    @property
    def job(self):
        return next((entry["future"] for entry in self.tasks.entries.values()), None)

    def rows(self,sql):
        return [dict(r) for r in self.w.db.execute(sql)]

    def dashboard(self):
        show({"workspace": str(self.path), "program": (self.w.config("scope") or {}).get("program"),
              "encrypted": (self.path / "scope.vault").exists(),
              "save chats": self.w.config("save_chats", False), **desk.metrics(self.w)})

    def scope(self):
        current = self.w.config("scope")
        if current:
            show(current)
            return
        data,_ = read_json(ask_path("Scope JSON file"),64000)
        show(data)
        confirm("I hold authorization and have reviewed these rules")
        self.w.authorize(data)

    def workspace(self):
        path = ask_path("Workspace directory")
        require(self.job is None, "Collect jobs before switching workspaces")
        new = open_workspace(path)
        self.w.db.close()
        self.path,self.w = path,new
        self.tasks.shutdown()
        self.tasks = Jobs(workers=self.w.config("workers", 1))
        self.pool = self.tasks
        self.reported = set()

    def sessions(self):
        show(self.rows("select * from sessions"))
        print("Use a separate browser profile per approved test account. Enter aliases only.")
        if ask("Create session? [y/N]").lower()=="y":
            session = self.w.session(ask("Account alias"), ask("Role"))
            print(f"Created session {session}.")

    def capture(self):
        show(self.rows("select * from sessions"))
        session = number("Session ID")
        path = ask_path("Local HAR path")
        index = number("Zero-based entry index")
        confirm("This entry belongs to this test account and meets program restrictions")
        item = self.w.capture(session, path, index)
        print(f"Imported evidence {item}.")

    def evidence(self):
        show(self.rows("select * from evidence order by id desc limit 100"))

    def findings(self):
        show(self.rows("select id,json_extract(data,'$.title') as title,status,reviewer from findings order by id"))

    def editor(self):
        self.findings()
        key = ask("Finding ID to edit, or ENTER to create")
        item = int(key) if key else None
        before = self.w.report(item) if item else {}
        print("Use sanitized notes only. ENTER retains an existing value. Use - to clear it.")
        data = {}
        for k in FIELDS:
            if before.get(k):
                show(before[k])
            value = ask(k)
            data[k] = "" if value=="-" else value or before.get(k,"")
        self.evidence()
        previous = [e["id"] for e in before.get("evidence",[])]
        show({"current evidence":previous})
        links = ask("Evidence IDs separated by spaces, ENTER to keep, - to clear")
        ids = ([] if links=="-" else list(map(int,links.split()))) if links else previous
        saved = self.w.save(data, ids, item, before if item else None)
        print(f"Saved finding {saved}.")

    def validate(self, item=None):
        self.findings()
        if item is None:
            item = number("Finding ID")
        show(review.check(self.w, item))
        snapshot = self.w.report(item)
        show(snapshot)
        show(STATES)
        status = ask("Decision (exact spelling)")
        reviewer = ask("Reviewer alias")
        confirmed = confirm("I checked scope, evidence, limitations and decision. For Verified I independently confirmed reproduction and impact")
        self.w.review(item,status,reviewer,confirmed,snapshot)

    def reports(self, item=None):
        if item is None:
            item = number("Finding ID")
        show(review.check(self.w, item))
        r = self.w.report(item)
        show(r)
        confirm("I reviewed this version for accuracy and sensitive data")
        export(r,ask_path("New output file (.md, .json, .html, .csv, .txt or .pdf)"))
        with self.w.db:
            self.w.event("exported report",item)

    def provider(self):
        show(self.w.config("ai",{}))
        show(list(advisor.PROVIDERS))
        name = ask("Provider")
        require(name in advisor.PROVIDERS,"Unknown provider")
        model = label(ask("Provider model ID"))
        port = number("Local server port") if name=="Local" else 8080
        require(1 <= port <= 65535,"Invalid port")
        self.w.setting("ai",{"provider":name,"model":model,"port":port})

    def fallback(self):
        show(self.w.config("ai_fallback", []))
        name = ask("Fallback provider or Enter to disable")
        if not name:
            self.w.setting("ai_fallback", [])
            return
        require(name in advisor.PROVIDERS, "Unknown provider")
        model = label(ask("Model ID"))
        port = number("Local port") if name == "Local" else 8080
        require(1 <= port <= 65535, "Invalid port")
        self.w.setting("ai_fallback", [dict(provider=name, model=model, port=port)])

    def route(self, packet, task="review"):
        primary = self.w.config("ai")
        require(primary, "Configure a provider first")
        configurations = [primary] + self.w.config("ai_fallback", [])
        print(packet)
        show({"approved destinations in order": configurations})
        confirm("I am permitted to send this exact packet to each listed destination if needed")
        start = time.monotonic()
        answer, actual, failures = advisor.routed(configurations, task=task, packet=packet,
            timeout=self.w.config("timeout", 30), retries=self.w.config("retries", 0))
        self.last_provider = actual
        self.run_id = usage.record(self.w, actual, answer, task, time.monotonic()-start, len(failures))
        show({"usage record": self.run_id})
        show({"response provider": actual, "earlier connection failures": failures})
        return answer

    def analysis(self, item=None):
        config = self.w.config("ai")
        require(config,"Configure a provider first")
        if item is None:
            item = number("Finding ID")
        report = self.w.report(item)
        source = "AI / " + json.dumps([config] + self.w.config("ai_fallback", []), sort_keys=True)
        saved = history.history(self.w, item, report, source)
        if saved:
            show({"saved unverified review": saved[0]["text"]})
            if ask("Request a fresh review? [y/N]").lower() != "y":
                return
        packet = json.dumps(report, ensure_ascii=True, indent=2)
        result = self.route(packet)
        show({"unverified model notes":result})
        with self.w.db:
            self.w.event("requested AI review",item)

        if ask("Save this unverified reply privately in this workspace? [y/N]").lower() == "y":
            history.remember(self.w, item, report, source, json.dumps(self.last_provider) + "\n" + result)

    def notes(self, item=None):
        self.findings()
        if item is None:
            item = number("Finding ID")
        report = self.w.report(item)
        show({"shared evidence": history.related(self.w, item),
              "private notes (1 = current version)": history.history(self.w, item, report)})
        note = ask("Private note or Enter to return")
        if note:
            history.remember(self.w, item, report, "Researcher", note)

    def import_report(self):
        try:
            self.preview_report()
        except (ValueError,OSError):
            with self.w.db:
                self.w.event("report import cancelled or rejected")
            raise

    def preview_report(self):
        batch = inbox.preview(self.w, ask_path("Report path (.xml .json .sarif .csv .pdf .md)"))
        print(f"{sum(batch.counts.values())} entries in {len(batch.counts)} groups. "
              f"Skipped {batch.skipped} outside the exact URL list.")
        if not batch.counts:
            return
        show(list(batch.counts)[:5])
        confirm("Save summary metadata only from this approved report")
        added = inbox.commit(self.w, batch)
        print(f"Added {added} new groups. Open Report inbox to review.")

    def browse(self):
        term = ask("Search by title, URL, source or rule ID. Enter shows all")
        offset = 0
        while True:
            rows = inbox.page(self.w, term, offset)
            if not rows:
                print("No more matches.")
                return
            show(rows)
            choice = ask("ID to start a draft, n for next page, or Enter to return")
            if not choice:
                return
            if choice.lower() == "n":
                offset += len(rows)
                continue
            data = inbox.draft(self.w, int(choice))
            show(data)
            confirm("Create a hypothesis from this summary")
            item = self.w.save(data, [])
            print(f"Created finding {item}. Open Report editor to attach evidence.")
            return

    def settings(self):
        for key,default,lo,hi in (("workers",1,1,8),("mb",DEFAULT_MB,1,32),("timeout",30,1,120),("retries",0,0,2)):
            value = ask(f"{key} [{self.w.config(key,default)}] ({lo}-{hi})")
            if value:
                n = int(value)
                require(lo <= n <= hi,"Outside allowed range")
                self.w.setting(key,n)

    def rules(self):
        item = number("Finding ID")
        rules,_ = read_json(ask_path("Documented role rules JSON"),128000)
        show(compare(self.w.report(item)["evidence"],rules,self.w.config("workers",1)))

    def plugin(self):
        items = plugins.catalog(self.w)
        show(items)
        name = ask("Installed plugin name")
        require(name in items and items[name]["installed"], "Install this checklist first")
        report = self.w.report(number("Finding ID"))
        if name == "status":
            result = plugins.run(name,report)
        else:
            result = plugins.checklist(self.w,name,report)
        show(result)

    def manage_plugin(self,action):
        show(plugins.catalog(self.w))
        name = ask("Checklist name")
        version = None
        if action in ("install","update","rollback"):
            version = number("Release number")
            show(plugins.verify(plugins.CATALOG[name][version]))
        plugins.change(self.w,action,name,confirm(f"Approve {action} for {name}"),version)

    def alert_settings(self):
        topics = {"Review","Job","Policy","Status","Reminders"}
        show({"optional":sorted(topics),"muted":self.w.config("muted",[])})
        muted = {v.strip() for v in ask("Comma-separated topics to mute or blank for none").split(",") if v.strip()}
        require(muted <= topics,"Unknown topic")
        self.w.setting("muted",sorted(muted))

    def schedule_policy(self):
        show(integrations.policies(self.w))
        key = number("Policy source ID")
        source = next((s for s in integrations.policies(self.w) if s["id"]==key),None)
        require(source,"Unknown policy source")
        minutes = number("Minutes between checks (5–10080, 0 disables)")
        if minutes and source["kind"] == "firecrawl":
            show({"recurring Firecrawl request":source["origin"],"interval minutes":minutes})
            confirm("Allow recurring retrieval of this URL while the full-screen workspace is open. Service credits may apply")
        audit.guard(self.w,"schedule",True)
        schedule.configure(self.w,key,minutes)
        print("Schedule saved. Open tui to run scheduled checks.")

    def share_review(self):
        data = team.packet(self.w,number("Finding ID"))
        show(data)
        confirm("I reviewed all fields for private information before export")
        audit.guard(self.w,"share",True)
        password = getpass("Review passphrase (share separately): ")
        require(password==getpass("Repeat passphrase: "),"Passphrases differ")
        team.write(ask_path("New review JSON file"),team.crypt(data,password))
        with self.w.db:
            self.w.event("exported protected review",data["finding"])

    @staticmethod
    def respond():
        password = getpass("Review passphrase: ")
        request = team.load(ask_path("Review JSON file"),"review",password)
        show(request)
        response = team.reply(request,ask("Reviewer alias"),ask("Review comment"))
        show(response)
        confirm("Write this reply to a new file")
        team.write(ask_path("New reply JSON file"),team.crypt(response,password))

    def receive(self):
        data = team.load(ask_path("Reply JSON file"),"comment",getpass("Review passphrase: "))
        show(data)
        confirm("Record this comment with an unverified reviewer alias")
        show({"comment":team.accept(self.w,data)})

    def comment(self):
        request = team.packet(self.w,number("Finding ID"))
        show({"comment": team.accept(self.w,team.reply(request,ask("Alias"),ask("Comment")))})

    def mail(self):
        import os
        address = os.getenv("SCOPEDESK_SMTP_USER","")
        show({"recipient":address,"host":os.getenv("SCOPEDESK_SMTP_HOST"),"unread":team.unread(self.w)})
        team.email_digest(self.w,address,confirm("Email this count over TLS"))

    def versions(self):
        key = number("Finding ID")
        show([dict(row,snapshot=json.loads(row["snapshot"])) for row in self.w.db.execute(
            "SELECT * FROM report_history WHERE finding=? ORDER BY id DESC LIMIT 20",(key,))])

    def messages(self):
        team.deliver(self.w)
        show(self.rows("SELECT * FROM alerts ORDER BY seen,id DESC LIMIT 100"))

    def poll_jobs(self):
        for job in self.tasks.list():
            if job["state"] in ("ready","failed") and job["id"] not in self.reported:
                with self.w.db:
                    team.notify(self.w,"Job",f"Job {job['id']} {job['state']}. Use collect {job['id']}.",
                                f"job:{job['id']}:{job['state']}")
                self.reported.add(job["id"])

    def import_folder(self, directory=None):
        directory = directory or ask_path("Folder of existing XML and JSON reports")
        results, batches = review.folder_preview(self.w, directory)
        self.approve_batch(results, batches)

    def approve_batch(self, results, batches):
        show(results)
        if not batches:
            print("No new reports to save.")
            return
        confirm(f"Import summaries from {len(batches)} reports into this workspace")
        added = inbox.commit_many(self.w, batches)
        print(f"Added {added} new groups. Type inbox to review them.")

    def check_draft(self, item=None):
        if item is None:
            item = number("Finding ID")
        show(review.check(self.w, item))

    def add_document(self):
        kind = ask("Document type (policy, workflow, roles, reference, openapi)").lower()
        path = ask_path("Sanitized text, Markdown or OpenAPI JSON file")
        content = context.read_document(kind, path)
        title = ask("Short title") or path.stem
        show({"title": title, "type": kind, "stored text": content})
        confirm("Save this reference to the local workspace")
        key = context.save(self.w, kind, title, content)
        print(f"Reference D{key} is available. Use docs to find it.")

    def documents(self):
        term = ask("Search saved documents or Enter for the latest 100")
        show(context.documents(self.w, term))
        key = ask("Document number to read or Enter to return")
        if key:
            show(context.document(self.w, int(key)))

    def select_docs(self):
        available = context.documents(self.w)
        if not available:
            return []
        show(available)
        return [int(part) for part in ask("Document numbers separated by spaces, Enter for none").split()]

    def request_assistance(self, task, data):
        config = self.w.config("ai")
        require(config, "Choose AI provider in menu 11 first")
        packet = json.dumps(data, ensure_ascii=True)
        answer = self.route(packet, task)
        with self.w.db:
            self.w.event("requested " + task)
        show({"unverified response": answer})
        return answer

    def chat(self, question=None, previous=None):
        require(self.w.config("ai"), "Choose AI provider in menu 11 first")
        if previous is None:
            key = ask("Finding number or Enter for workspace counts only")
            item = int(key) if key else None
            ids = self.select_docs()
            turns = []
        else:
            item, ids, turns = previous
        thread_id = None
        while True:
            question = question or ask("Ask about the selected material or Enter to leave")
            if not question:
                return
            data = context.packet(self.w, question, ids, item, turns)
            answer = self.request_assistance("chat", data)
            context.check_citations(answer, data, required=False)
            turns.append({"question": question, "answer": answer})
            if self.w.config("save_chats", False):
                if thread_id is None:
                    thread_id = desk.save_chat(self.w, item, ids, self.last_provider, turns)
                else:
                    with self.w.db:
                        self.w.db.execute("UPDATE conversations SET turns=? WHERE id=?",
                                          (json.dumps(turns), thread_id))
                        provenance = self.last_provider["provider"] + "/" + self.last_provider["model"]
                        recorded = self.w.db.execute("SELECT provider FROM conversations WHERE id=?", (thread_id,)).fetchone()[0]
                        if provenance not in recorded.split(" -> "):
                            self.w.db.execute("UPDATE conversations SET provider=? WHERE id=?",
                                              (recorded + " -> " + provenance, thread_id))
            question = None

    def draft_summary(self, item=None):
        require(self.w.config("ai"), "Choose AI provider in menu 11 first")
        if item is None:
            item = number("Finding ID")
        data = context.packet(self.w, "Draft an executive summary", self.select_docs(), item)
        report = data["finding"]
        require(report["evidence"] or data["documents"], "Attach evidence or select a reference first")
        show({"current summary": report["summary"]})
        answer = self.request_assistance("draft", data)
        context.check_citations(answer, data)
        confirm("Replace the summary and reset the decision to Hypothesis")
        context.apply_summary(self.w, item, report, answer)
        print(f"Updated finding {item}. Type check {item} to review it.")

    def incomplete(self):
        for row in self.w.db.execute("SELECT id FROM findings ORDER BY id"):
            result = review.check(self.w, row[0])
            if result["missing"] or result["review flags"]:
                show(result)

    def vault_copy(self):
        require(self.job is None, "Collect jobs before switching workspaces")
        from .vault import Vault
        destination = ask_path("New folder for encrypted copy").absolute()
        require(not destination.exists(), "Choose a new folder")
        password = getpass("New passphrase (12+ characters): ")
        require(len(password) >= 12 and password == getpass("Repeat passphrase: "), "Check your passphrase")
        destination.mkdir(mode=0o700, parents=True)
        Vault(destination, password, source=self.w.db).close()
        copy = Workspace(destination, password)
        require(copy.db.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "Vault verification failed")
        self.w.db.close()
        self.path, self.w = destination, copy
        print("Opened encrypted copy. The previous workspace and exported reports stay in their original format.")

    def conversations(self):
        show(self.rows("SELECT id,created,provider,finding FROM conversations ORDER BY id DESC LIMIT 100"))
        key = ask("Conversation ID or Enter to return")
        if not key:
            return
        row = self.w.db.execute("SELECT * FROM conversations WHERE id=?", (int(key),)).fetchone()
        require(row, "Unknown conversation")
        turns = json.loads(row["turns"])
        show(turns)
        if ask("Resume with the current provider and latest finding? [y/N]").lower() == "y":
            self.chat(previous=(row["finding"], json.loads(row["documents"]), turns))

    def full_report(self, item=None):
        if item is None:
            item = number("Finding ID")
        data = context.packet(self.w, "Edit the existing report", self.select_docs(), item)
        report = data["finding"]
        require(report["evidence"] or data["documents"], "Attach evidence or a document first")
        data["fields"] = list(FIELDS)
        proposal = desk.proposed_report(self.request_assistance("report", data), data)
        changes = {k: {"before": report[k], "after": v} for k, v in proposal.items() if v != report[k]}
        if not changes:
            print("No edits proposed.")
            return
        show(changes)
        confirm("Apply these edits and reset the decision to Hypothesis")
        self.w.save(proposal, [e["id"] for e in report["evidence"]], item, snapshot=report)

    def ollama(self):
        names = desk.ollama_models()
        require(names, "No models installed in the local Ollama service")
        show(dict(enumerate(names, 1)))
        key = number("Choose a local model number")
        require(1 <= key <= len(names), "Unknown model")
        self.w.setting("ai", {"provider": "Local", "port": 11434, "model": names[key-1]})
        print("Local model selected.")

    def store_key(self):
        import sys
        require(sys.platform == "win32" and sys.stdin.isatty(), "Open an interactive Windows console")
        provider = ask("OpenAI, OpenRouter, Gemini or Anthropic")
        require(provider in advisor.PROVIDERS and provider != "Local", "Choose a cloud provider")
        confirm("Save or replace this provider key for all ScopeDesk workspaces in this Windows account")
        preferences.windows_key(provider, getpass("Provider API key: "))
        print("Saved in Windows Credential Manager. Environment variables take priority.")

    def backup(self):
        dest = ask_path("New backup directory")
        recovery.backup(self.w, dest)
        print("Backup created in", ascii(str(dest)))

    def restore(self):
        origin = ask_path("Trusted ScopeDesk backup directory")
        dest = ask_path("New workspace directory")
        password = getpass("Vault passphrase: ") if (origin / "scope.vault").exists() else None
        recovery.restore(origin, dest, password)
        print("Restored. Use Workspace to open", ascii(str(dest)))

    def queue_folder(self):
        require(self.w.config("scope"), "Set up program scope first")
        path = ask_path("Directory of existing reports").absolute()
        require(path.is_dir(), "Choose a directory")
        self.enqueue("Report folder", str(path))

    def background(self):
        self.enqueue("Evidence summary", None)

    def enqueue(self, name, folder):
        with self.w.db:
            require(self.w.db.execute("SELECT count(*) FROM pending_jobs").fetchone()[0] < self.tasks.limit,
                    "Collect or cancel old jobs first")
            key = self.w.db.execute("INSERT INTO pending_jobs(name,folder) VALUES(?,?)", (name,folder)).lastrowid
        self.resume(key)

    def resume(self, key):
        row = self.w.db.execute("SELECT name,folder FROM pending_jobs WHERE id=?", (key,)).fetchone()
        require(row, "Unknown job ID")
        name, folder = row
        if name == "Report folder":
            scope = self.w.config("scope")
            require(scope, "Set up program scope first")
            digests = [(r[0],) for r in self.w.db.execute("SELECT DISTINCT digest FROM imports")]
            self.tasks.submit(name, desk.prepare_folder, Path(folder), scope,
                              self.w.config("mb", DEFAULT_MB), digests, job_id=key)
        else:
            require(name == "Evidence summary", "Unknown job type")
            rows = [tuple(r) for r in self.w.db.execute("SELECT status,body_bytes FROM evidence")]
            self.tasks.submit(name, desk.evidence_summary, rows, job_id=key)
        print(f"Queued job {key}. Type jobs for results.")

    def job_list(self):
        active = {r["id"]:r["state"] for r in self.tasks.list()}
        return [dict(row, state=active.get(row["id"], "resume required"))
                for row in self.w.db.execute("SELECT * FROM pending_jobs ORDER BY id")]

    def jobs(self):
        show(self.job_list())
        if len(self.tasks.entries) == 1 and self.job.done():
            self.collect_job(next(iter(self.tasks.entries)))
        else:
            print("Use collect <id>, resume <id> or cancel <id>.")

    def remove_job(self, key):
        with self.w.db:
            require(self.w.db.execute("DELETE FROM pending_jobs WHERE id=?", (key,)).rowcount, "Unknown job ID")

    def cancel_job(self, key):
        if key in self.tasks.entries:
            self.tasks.cancel(key)
        self.remove_job(key)

    def collect_job(self, key):
        result = self.tasks.collect(key)
        if isinstance(result, tuple):
            self.approve_batch(*result)
        elif result is not None:
            show(result)
        self.remove_job(key)

    def add_policy(self):
        kind = ask("Policy source (local or firecrawl)")
        origin = str(ask_path("Policy file")) if kind == "local" else ask("Public policy HTTPS URL")
        if kind == "firecrawl":
            integrations.public_url(origin)
            show({"documentation URL sent to Firecrawl": origin})
            confirm("Retrieve this public program policy through Firecrawl")
        text = integrations.fetch_source(kind, origin, self.w.config("timeout", 30))
        show({"policy text": text})
        title = ask("Policy title")
        confirm("Save this reference and its source for future comparisons")
        show({"document": integrations.subscribe(self.w, kind, origin, title, text)})

    def sync_policy(self):
        for source in integrations.policies(self.w):
            show({"checking": source["origin"], "source": source["kind"]})
            try:
                if source["kind"] == "firecrawl":
                    confirm("Retrieve this public policy through Firecrawl for comparison")
                text = integrations.fetch_source(source["kind"], source["origin"], self.w.config("timeout", 30))
                result = integrations.policy_diff(self.w, source, text)
                show(result)
                if result["changed"]:
                    confirm("Keep this revision as a reference. Review program scope separately")
                    integrations.subscribe(self.w, source["kind"], source["origin"], source["title"], text)
                else:
                    with self.w.db:
                        self.w.db.execute("UPDATE policy_sources SET checked=CURRENT_TIMESTAMP WHERE id=?", (source["id"],))
            except (OSError, ValueError, KeyError, http.client.HTTPException) as exc:
                print("Policy check failed:", ascii(str(exc))[:240])

    def watch_policy(self):
        enabled = not self.w.config("policy_auto_check", False)
        self.w.setting("policy_auto_check", enabled)
        print("Check subscribed policies on startup", "enabled" if enabled else "disabled")

    def github(self):
        repo = ask("Your GitHub owner/repository (requires gh auth login)")
        action = ask("info, issues, docs, branch, review, issue or draft") or "info"
        params = {}
        if action=="review":
            params["number"] = number("Pull request number")
        if action in ("draft","issue"):
            params["title"] = ask("Public-safe title")
            if action=="draft":
                params["head"] = ask("Existing branch targeting the default branch")
        show({"repository":repo,"operation":action,"parameters":params})
        result = integrations.repository_action(self.w,repo,action,params,confirm("Approve this GitHub operation"))
        show(result)
        if action=="docs":
            confirm("Keep this README as a local reference")
            context.save(self.w,"reference",repo+" README",result)

    def tui(self):
        try:
            from .tui import ResearchDesk
        except ImportError:
            print('Textual is missing. Opening the console menu. Install it with python -m pip install ".[tui]"')
            return
        self.scheduler = schedule.Scheduler()
        try:
            pending = ResearchDesk(self).run()
        finally:
            self.scheduler.close(self.w)
        if pending:
            try:
                self.command(pending)
            except (ValueError, OSError, sqlite3.Error, OverflowError, KeyError, TypeError,
                    IndexError, http.client.HTTPException, RecursionError) as exc:
                print("Action failed:", ascii(str(exc))[:240])

    def calculator(self):
        show(desk.cvss_score(ask("CVSS 3.1 vector")))

    def toggle_history(self):
        enabled = not self.w.config("save_chats", False)
        if enabled:
            confirm("Store future chat questions and answers in this workspace")
        self.w.setting("save_chats", enabled)
        print("Chat saving", "enabled" if enabled else "disabled")

    def index_docs(self):
        from itertools import islice
        records = list(islice(retrieval.passages(self.w), 2001))
        require(len(records) <= 2000, "This local index supports up to 2,000 passages")
        require(records, "Add a reference or subscribe to a policy first")
        model = label(ask("Installed Ollama embedding model"))
        show({"model": model, "passages": len(records), "documents":
              sorted({p["source"].split("@")[0] for p in records})})
        confirm("Send these reference texts to Ollama on 127.0.0.1:11434 and replace this workspace index")
        show({"indexed passages": retrieval.index(self.w, model, records)})

    def retrieve(self, mode, question):
        semantic = mode in ("semantic", "rag semantic")
        if semantic:
            print("Embedding the question with Ollama on 127.0.0.1:11434.")
        records = retrieval.lookup(self.w, question, semantic)
        if mode in ("find", "semantic"):
            show(records)
            return
        require(records, "No matching references. Nothing sent.")
        packet = json.dumps({"question": question, "passages": records}, ensure_ascii=True)
        answer = self.route(packet, "sources")
        try:
            result = retrieval.audit(answer, records)
        except ValueError:
            result = {"status": "Inconclusive", "reason": "Invalid response format. No claims displayed."}
        with self.w.db:
            self.w.db.execute("UPDATE ai_runs SET citations=? WHERE id=?",
                              (result["status"], self.run_id))
        show(result)

    def set_rates(self):
        config = self.w.config("ai_fallback", []) if ask("Price fallback instead of primary? [y/N]").lower() == "y" else [self.w.config("ai")]
        require(config and config[0], "Configure the model first")
        show(config[0])
        usage.prices(self.w, config[0], float(ask("Input USD per million tokens")),
                     float(ask("Output USD per million tokens")))

    def command(self, text):
        for mode in ("rag semantic", "semantic", "find", "rag"):
            if text.lower().startswith(mode + " "):
                self.retrieve(mode, text[len(mode)+1:].strip())
                return
        if text.lower().startswith("rate "):
            key = int(text[5:])
            confidence = number("Your confidence before checking the answer (0–100)")
            verdict = ask("After checking sources, is the answer supported? yes/no").lower()
            usage.rate(self.w, key, confidence, verdict)
            return
        if text.lower().startswith("remember "):
            title = label(text[9:])
            content = label(ask("Private workspace memory (local search only)"))
            with self.w.db:
                key = self.w.db.execute("INSERT INTO memories(title,content) VALUES(?,?)", (title,content)).lastrowid
                self.w.event("saved workspace memory",key)
            return
        for prefix, function in (("search ", search.evidence), ("recall ", search.memory)):
            if text.casefold().startswith(prefix):
                show(function(self.w, text[len(prefix):]))
                return
        match_job = re.fullmatch(r"(collect|cancel|resume) ([0-9]+)", text.lower())
        if match_job:
            action, key = match_job.groups()
            {"collect": self.collect_job, "cancel": self.cancel_job, "resume": self.resume}[action](int(key))
            return
        if text.lower().startswith("ask "):
            self.chat(text[4:].strip())
            return
        phrase = " ".join(text.lower().split())
        action = re.fullmatch(r"(resolve|read alert) ([0-9]+)", phrase)
        if action:
            (team.resolve if action[1]=="resolve" else team.acknowledge)(self.w,int(action[2]))
            return
        if phrase in ("plugin install","plugin update","plugin rollback","plugin remove","plugin revoke"):
            return self.manage_plugin(phrase.split()[1])
        shortcuts = {
            "imports":lambda:show(self.rows("SELECT digest,count(*) AS groups_seen,sum(occurrences) AS entries FROM imports GROUP BY digest")),
            "email count":self.mail, "versions":self.versions,
            "remind":lambda:team.remind(self.w,number("Finding ID"),ask("UTC date YYYY-MM-DD")),
            "audit":lambda:show(audit.verify(self.w.db)), "alert settings":self.alert_settings,
            "plugin run":self.plugin,
            "policy schedule":self.schedule_policy,
            "schedules":lambda:show(self.rows("SELECT * FROM scheduled_checks")),
            "review copy":self.share_review, "review reply":self.respond, "review import":self.receive,
            "comment":self.comment, "comments":lambda:show(team.comments(self.w)), "alerts":self.messages,
            "updates": lambda: show(preferences.updates()), "store key": self.store_key,
            "backup": self.backup, "restore": self.restore,
            "recovery": lambda: show(self.rows("SELECT slot,changed FROM editor_drafts")),
            "usage": lambda: show(self.rows("SELECT * FROM ai_runs ORDER BY id DESC LIMIT 100")),
            "models": lambda: show(usage.comparison(self.w)),
            "prices": self.set_rates, "index docs": self.index_docs,
            "tui": self.tui, "doctor": lambda: show(diagnostics.check()), "ai fallback": self.fallback,
            "policy add": self.add_policy, "policy sync": self.sync_policy, "policy watch": self.watch_policy,
            "policies": lambda: show(integrations.policies(self.w)), "github": self.github,
            "plugins": lambda: show(plugins.catalog(self.w)),
            "edit": self.editor, "provider": self.provider, "settings": self.settings,
            "scope": self.scope, "sessions": self.sessions, "capture": self.capture,
            "dashboard": self.dashboard, "ollama": self.ollama, "chats": self.conversations,
            "save chats": self.toggle_history, "vault": self.vault_copy, "cvss": self.calculator,
            "process": self.background, "jobs": self.jobs, "queue folder": self.queue_folder,
            "add doc": self.add_document, "docs": self.documents, "chat": self.chat,
            "summarize my workspace": self.dashboard, "show incomplete findings": self.incomplete,
            "import": self.import_report, "import folder": self.import_folder,
            "import reports": self.import_folder, "inbox": self.browse,
            "show inbox": self.browse, "notes": self.notes, "show findings": self.findings,
            "show dashboard": self.dashboard, "practice": lambda: show(review.practice()),
        }
        if phrase in shortcuts:
            shortcuts[phrase]()
            return
        match = re.fullmatch(r"(write report|draft|check|review|export|show|notes for|ai review|validate) (?:finding |report )?([0-9]+)", phrase)
        if match:
            action, key = match.groups()
            handlers = {"write report": self.full_report, "draft": self.draft_summary, "check": self.check_draft, "review": self.check_draft,
                        "export": self.reports, "show": lambda item: show(self.w.report(item)),
                        "notes for": self.notes, "ai review": self.analysis, "validate": self.validate}
            item = int(key)
            require(0 < item < 2**63, "Invalid finding ID")
            handlers[action](item)
            return
        if phrase not in ("help", "?"):
            print("Unknown command. Try one of these.")
        print("imports | versions | remind | email count | audit | alert settings | plugins | plugin install | plugin update | plugin rollback | plugin revoke | plugin remove | plugin run | policy schedule | schedules")
        print("review copy | review reply | review import | comment | comments | resolve 1 | alerts | read alert 1")
        print("backup | restore | recovery | resume 1 | updates | store key")
        print("remember <title> | find <words> | index docs | semantic <question> | rag <question> | rag semantic <question>")
        print("usage | models | prices | rate 1")
        print("dashboard | write report 1 | ollama | chats | save chats | vault | cvss | process | queue folder | jobs")
        print("add doc | docs | chat | ask <question> | draft 1 | show incomplete findings")
        print("show dashboard | show findings | import | import folder | inbox | practice")
        print("show finding 1 | check 1 | notes for 1 | ai review 1 | validate 1 | export 1")
        print("tui | search status:200 role:reader | recall <words> | doctor | plugins | github")
        print("ai fallback | policy add | policies | policy sync | policy watch | collect 1 | cancel 1")

    def loop(self):
        actions = {"Dashboard":self.dashboard,"Program and scope":self.scope,"Workspace":self.workspace,
                   "Test accounts and sessions":self.sessions,"Import assessment evidence":self.capture,
                   "Evidence viewer":self.evidence,"Findings":self.findings,"Report editor":self.editor,
                   "Validation queue":self.validate,"Export report":self.reports,"AI provider":self.provider,
                   "AI review":self.analysis,"Comparison and plugins":self.plugin,"Settings":self.settings,
                   "Compare documented role rules":self.rules,
                   "Activity log":lambda:show(self.rows("select * from events order by id desc limit 100")),
                   "Import existing report": self.import_report,
                   "Report inbox": self.browse,
                   "Private notes and related findings": self.notes,
                   "Import a folder of reports": self.import_folder,
                   "Check a draft": self.check_draft,
                   "Run a local practice review": lambda: show(review.practice()),
                   "Add reference document": self.add_document,
                   "Search references": self.documents,
                   "Ask about selected material": self.chat,
                   "Draft executive summary": self.draft_summary,
                   "Show incomplete findings": self.incomplete,
                   "Draft full report": self.full_report, "CVSS 3.1": self.calculator,
                   "Detect Ollama models": self.ollama, "Saved chats": self.conversations,
                   "Toggle chat saving": self.toggle_history, "Encrypted copy": self.vault_copy,
                   "Process saved evidence": self.background, "Job results": self.jobs,
                   "Queue report folder": self.queue_folder}
        actions.update({"Full-screen workspace": self.tui, "Dependency diagnostics": lambda: show(diagnostics.check()),
                        "AI fallback": self.fallback, "Add policy source": self.add_policy,
                        "Compare subscribed policies": self.sync_policy, "Owned GitHub repository": self.github})
        while True:
            self.poll_jobs()
            desk.menu(actions, self.path, self.w, self.job)
            count = team.unread(self.w)
            if count:
                print(f"{count} unread notifications. Type alerts to view.")
            if not self.w.config("scope"):
                print("New workspace. Choose 2 to load scope or 3 to open another workspace.")
            try:
                choice = ask("Number, command, help or q")
                if choice.lower() in ("q", "quit", "exit"):
                    return
                if not choice.isdecimal():
                    self.command(choice)
                    continue
                i = int(choice)
                require(1 <= i <= len(actions),"Unknown selection")
                list(actions.values())[i-1]()
            except (ValueError,OverflowError,OSError,sqlite3.Error,TypeError,KeyError,IndexError,http.client.HTTPException,RecursionError) as exc:
                print("Action failed:",ascii(str(exc))[:240])
            except KeyboardInterrupt:
                print("\nAction cancelled.")


def main():
    parser = argparse.ArgumentParser(description="ScopeDesk offline assessment workbench")
    parser.add_argument("--version", action="version", version="ScopeDesk " + __version__)
    parser.add_argument("--tui", action="store_true", help="Open the full-screen terminal interface")
    parser.add_argument("--console", action="store_true", help="Use the numbered menu")
    parser.add_argument("--reply",action="store_true",help="Reply to an encrypted review without opening a workspace")
    parser.add_argument("--doctor", action="store_true", help="Check dependencies and exit")
    parser.add_argument("--workspace",default=str(Path.home()/".scopedesk"/"default"))
    parser.add_argument("--practice", action="store_true", help="Run a disposable report review and exit")
    args = parser.parse_args()
    if args.doctor:
        show(diagnostics.check())
        return
    if args.practice:
        show(review.practice())
        return
    try:
        if args.reply:
            Console.respond()
            return
        app = Console(args.workspace)
        try:
            if app.w.config("policy_auto_check", False):
                app.sync_policy()
            if args.tui and not args.console:
                app.tui()
            app.loop()
        finally:
            app.pool.shutdown(wait=True)
            app.w.db.close()
    except (EOFError,KeyboardInterrupt):
        pass
    except (ValueError,OSError,sqlite3.Error,KeyError,TypeError,RecursionError) as exc:
        parser.exit(1,"Workspace error: " + ascii(str(exc)) + "\n")


if __name__ == "__main__":
    main()

