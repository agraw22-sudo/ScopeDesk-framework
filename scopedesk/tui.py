"""Full-screen interface for local records. Interactive edits use the console."""
import json

from rich.text import Text
from textual import on
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, DataTable, Footer, Header, Input, Static

from . import __version__, usage, context, desk, diagnostics, search


def plain(value):
    text = value if isinstance(value, str) else json.dumps(value, indent=2, ensure_ascii=False)
    return Text("".join(c for c in text if c.isprintable() or c in "\n\t"))


class ResearchDesk(App):
    TITLE = "ScopeDesk " + __version__
    SUB_TITLE = "Research workspace"
    CSS = """
    Screen { background: #0d121b; }
    Header { background: #172235; }
    #nav { width: 23; padding: 1; background: #121c2a; }
    #nav Button { width: 100%; margin-bottom: 1; border: none; }
    #body { height: 1fr; }
    #main { width: 1fr; padding: 1 2; }
    #status { height: 3; color: #74d9ce; }
    #query { margin-bottom: 1; }
    #records { height: 1fr; min-height: 4; }
    #details { padding: 1; border: solid #263950; height: 10; margin-top: 1; }
    #hint { height: 2; color: #a6b3c8; }
    Footer { background: #172235; }
    """
    BINDINGS = [("q", "quit", "Back to console"), ("ctrl+f", "focus_search", "Search"),
                ("ctrl+r", "refresh", "Refresh"), ("escape", "quit", "Console")]
    VIEWS = ("Dashboard", "Evidence", "Findings", "References", "Memory", "Jobs", "Activity",
             "Program", "Accounts", "Providers", "Policies", "Plugins", "Settings", "Diagnostics", "AI usage", "Models", "Passages")

    def __init__(self, console):
        super().__init__()
        self.controller = console
        self.view, self.records = "Dashboard", []

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal(id="body"):
            with VerticalScroll(id="nav"):
                for index, name in enumerate(self.VIEWS):
                    yield Button(name, id="view-" + str(index), variant="primary" if index == 0 else "default")
            with Vertical(id="main"):
                yield Static(id="status")
                yield Input(placeholder='Filter evidence with status:200 role:reader, or type :help', id="query")
                yield DataTable(id="records", cursor_type="row", zebra_stripes=True)
                with VerticalScroll(id="details"):
                    yield Static("Select a row to read its details.", id="detail-text", markup=False)
                yield Static("Try :rag <question>, :index docs, :remember <title> or :help. Esc returns to the console.", id="hint", markup=False)
        yield Footer()

    def on_mount(self):
        self.refresh_records()
        self.set_interval(1, self.update_status)

    def update_status(self):
        counts = desk.metrics(self.controller.w)
        state = f"{len(self.controller.tasks.entries)} jobs"
        self.query_one("#status", Static).update(plain(
            f"{self.view}   |   {counts['evidence']} evidence   {sum(r['count'] for r in counts['findings'])} findings   {state}\n"
            + str(self.controller.path)))

    @on(Button.Pressed)
    def choose_view(self, event):
        if event.button.id and event.button.id.startswith("view-"):
            self.view = self.VIEWS[int(event.button.id.split("-")[1])]
            for button in self.query(Button):
                button.variant = "primary" if button is event.button else "default"
            self.query_one("#query", Input).value = ""
            self.refresh_records()

    @on(Input.Submitted, "#query")
    def submitted(self, event):
        if event.value.startswith(":"):
            self.exit(event.value[1:].strip())
        else:
            self.refresh_records()

    @on(Input.Changed, "#query")
    def query_changed(self, event):
        if not event.value.startswith(":"):
            self.refresh_records()

    def refresh_records(self):
        workspace = self.controller.w
        query = self.query_one("#query", Input).value
        table = self.query_one("#records", DataTable)
        table.clear(columns=True)
        table.add_columns("ID", "Record", "Details")
        self.records = []
        try:
            if self.view == "AI usage":
                records = self.controller.rows("SELECT * FROM ai_runs ORDER BY id DESC LIMIT 100")
                rows = [(r["id"], r["model"], r["task"] + " / " + str(r["elapsed_ms"]) + " ms") for r in records]
            elif self.view == "Models":
                records = usage.comparison(workspace)
                rows = [(i+1, r["model"], f"{r['task']} / {r['replies']} replies") for i,r in enumerate(records)]
            elif self.view == "Passages":
                from .retrieval import lookup
                records = lookup(workspace, query, limit=20) if query.strip() else []
                rows = [(r["source"], r["title"], r["text"][:70]) for r in records]
            elif self.view == "Evidence":
                records = search.evidence(workspace, query)
                rows = [(r["id"], r["method"] + " " + r["url"], f"{r['status']}  {r['role']}") for r in records]
            elif self.view == "Memory":
                records = search.memory(workspace, query)
                rows = [(r["id"], r["title"], r["kind"] + " / " + r["detail"]) for r in records]
            elif self.view == "References":
                records = [context.document(workspace, r["id"]) for r in context.documents(workspace, query)]
                rows = [(r["id"], r["title"], r["kind"]) for r in records]
            elif self.view == "Findings":
                records = [dict(workspace.report(r[0]), id=r[0]) for r in workspace.db.execute("SELECT id FROM findings ORDER BY id DESC LIMIT 100")]
                records = [r for r in records if query.casefold() in json.dumps(r).casefold()]
                rows = [(r["id"], r["title"], r["status"]) for r in records]
            elif self.view == "Jobs":
                records = self.controller.tasks.list()
                rows = [(r["id"], r["name"], r["state"]) for r in records]
            elif self.view in ("Activity", "Accounts", "Policies"):
                sql = {"Activity": "SELECT * FROM events ORDER BY id DESC LIMIT 100",
                       "Accounts": "SELECT * FROM sessions ORDER BY id DESC LIMIT 100",
                       "Policies": "SELECT * FROM policy_sources ORDER BY id DESC LIMIT 100"}[self.view]
                records = [dict(r) for r in workspace.db.execute(sql)]
                records = [r for r in records if query.casefold() in json.dumps(r).casefold()]
                rows = [(r["id"], r.get("action", r.get("alias", r.get("title", ""))),
                         r.get("at", r.get("role", r.get("kind", "")))) for r in records]
            else:
                data = {"Dashboard": lambda: desk.metrics(workspace),
                        "Program": lambda: workspace.config("scope", {"setup": "Use :scope to import program rules"}),
                        "Providers": lambda: {"primary": workspace.config("ai"), "fallback": workspace.config("ai_fallback", [])},
                        "Diagnostics": diagnostics.check,
                        "Plugins": lambda: {p["name"]: p for p in diagnostics.check()["installed plugins"]},
                        "Settings": lambda: {k: workspace.config(k, default) for k, default in
                            (("workers", 1), ("mb", 8), ("timeout", 30), ("retries", 0), ("save_chats", False), ("policy_auto_check", False))}}[self.view]()
                records = [{"name": k, "value": v} for k, v in data.items()]
                rows = [(index+1, r["name"], str(r["value"])[:150]) for index, r in enumerate(records)]
            self.records = records
            for index, row in enumerate(rows):
                table.add_row(*(plain(str(value)) for value in row), key=str(index))
            self.query_one("#detail-text", Static).update(plain("Select a row to read its details." if rows else "No matching records."))
        except (ValueError, KeyError, TypeError) as exc:
            self.query_one("#detail-text", Static).update(plain(str(exc)))
        self.update_status()

    @on(DataTable.RowHighlighted, "#records")
    def read_row(self, event):
        if event.row_key.value is not None:
            index = int(event.row_key.value)
            if 0 <= index < len(self.records):
                row = self.records[index]
                if self.view == "Memory":
                    row = search.read(self.controller.w, row["kind"], row["id"])
                self.query_one("#detail-text", Static).update(plain(row))

    def action_focus_search(self):
        self.query_one("#query", Input).focus()

    def action_refresh(self):
        self.refresh_records()

    def action_quit(self):
        self.exit()
