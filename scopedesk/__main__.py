import argparse
from concurrent.futures import ThreadPoolExecutor
from getpass import getpass
import http.client
import json
import sqlite3
import re
from pathlib import Path

from . import advisor, context, desk, history, inbox, plugins, review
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
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.job = None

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
        export(r,ask_path("New output file (.md, .json, .html or .pdf)"))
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

    def analysis(self, item=None):
        config = self.w.config("ai")
        require(config,"Configure a provider first")
        if item is None:
            item = number("Finding ID")
        report = self.w.report(item)
        source = "AI / " + json.dumps(config, sort_keys=True)
        saved = history.history(self.w, item, report, source)
        if saved:
            show({"saved unverified review": saved[0]["text"]})
            if ask("Request a fresh review? [y/N]").lower() != "y":
                return
        packet = json.dumps(report, ensure_ascii=True, indent=2)
        print(packet)
        print("Destination:",config["provider"]," Model:",ascii(config["model"]))
        confirm("I am permitted to send this exact packet to this provider")
        result = advisor.analyze(**config,packet=packet,timeout=self.w.config("timeout",30),
                                 retries=self.w.config("retries",0))
        show({"unverified model notes":result})
        with self.w.db:
            self.w.event("requested AI review",item)

        if ask("Save this unverified reply privately in this workspace? [y/N]").lower() == "y":
            history.remember(self.w, item, report, source, result)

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
        batch = inbox.preview(self.w, ask_path("Burp issues XML or ZAP JSON path"))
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
        show(["status",*plugins.available()])
        name = ask("Plugin name")
        if name!="status":
            confirm("I trust this installed plugin to run Python with my user permissions")
        show(plugins.run(name,self.w.report(number("Finding ID"))))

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
        print(packet)
        show({"destination": config})
        confirm("Send the displayed data to this provider")
        answer = advisor.analyze(**config, task=task, packet=packet,
                                 timeout=self.w.config("timeout", 30), retries=self.w.config("retries", 0))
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
                    thread_id = desk.save_chat(self.w, item, ids, self.w.config("ai"), turns)
                else:
                    with self.w.db:
                        self.w.db.execute("UPDATE conversations SET turns=? WHERE id=?",
                                          (json.dumps(turns), thread_id))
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

    def queue_folder(self):
        require(self.job is None, "Collect the previous job first")
        scope = self.w.config("scope")
        require(scope, "Set up program scope first")
        path = ask_path("Directory of existing reports").absolute()
        digests = [(row[0],) for row in self.w.db.execute("SELECT DISTINCT digest FROM imports")]
        self.job = self.pool.submit(desk.prepare_folder, path, scope, self.w.config("mb", DEFAULT_MB), digests)
        print("Preparing import. Type jobs to review and approve it.")

    def background(self):
        require(self.job is None, "Use jobs to collect the previous result first")
        rows = [tuple(r) for r in self.w.db.execute("SELECT status,body_bytes FROM evidence")]
        self.job = self.pool.submit(desk.evidence_summary, rows)
        print("Processing saved evidence. Type jobs for results.")

    def jobs(self):
        if self.job is None:
            print("No pending work.")
        elif self.job.done():
            job, self.job = self.job, None
            result = job.result()
            if isinstance(result, tuple):
                self.approve_batch(*result)
            else:
                show(result)
        else:
            print("Still processing. Type jobs again later.")

    def calculator(self):
        show(desk.cvss_score(ask("CVSS 3.1 vector")))

    def toggle_history(self):
        enabled = not self.w.config("save_chats", False)
        if enabled:
            confirm("Store future chat questions and answers in this workspace")
        self.w.setting("save_chats", enabled)
        print("Chat saving", "enabled" if enabled else "disabled")

    def command(self, text):
        if text.lower().startswith("ask "):
            self.chat(text[4:].strip())
            return
        phrase = " ".join(text.lower().split())
        shortcuts = {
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
        print("dashboard | write report 1 | ollama | chats | save chats | vault | cvss | process | queue folder | jobs")
        print("add doc | docs | chat | ask <question> | draft 1 | show incomplete findings")
        print("show dashboard | show findings | import | import folder | inbox | practice")
        print("show finding 1 | check 1 | notes for 1 | ai review 1 | validate 1 | export 1")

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
        while True:
            desk.menu(actions, self.path, self.w, self.job)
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
    parser.add_argument("--workspace",default=str(Path.home()/".scopedesk"/"default"))
    parser.add_argument("--practice", action="store_true", help="Run a disposable report review and exit")
    args = parser.parse_args()
    if args.practice:
        show(review.practice())
        return
    try:
        app = Console(args.workspace)
        try:
            app.loop()
        finally:
            app.pool.shutdown(wait=True)
            app.w.db.close()
    except (EOFError,KeyboardInterrupt):
        pass
    except (ValueError,OSError,sqlite3.Error) as exc:
        parser.exit(1,"Workspace error: " + ascii(str(exc)) + "\n")


if __name__ == "__main__":
    main()

