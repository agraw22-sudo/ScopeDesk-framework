"""Full-screen interface for local records. Use Ctrl+P to open workspace commands."""
import json

from rich.text import Text
from . import team, plugins
from .screens import Editor, Compare
from textual import on
from textual.app import App, ComposeResult, SystemCommand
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
    Screen { background: $background; }
    Header { background: $panel; }
    #nav { width: 23; padding: 1; background: $surface; }
    #nav Button { width: 100%; margin-bottom: 1; border: none; }
    #body { height: 1fr; }
    #main { width: 1fr; padding: 1 2; }
    #status { height: 3; color: $accent; }
    #query { margin-bottom: 1; }
    #records { height: 1fr; min-height: 4; }
    #details { padding: 1; border: solid $primary; height: 10; margin-top: 1; }
    #hint { height: 2; color: $text-muted; }
    Footer { background: $panel; }
    """
    BINDINGS = [("ctrl+n", "new", "New"), ("ctrl+e", "edit", "Edit"),
                ("ctrl+d", "compare", "Compare"), ("f6", "cycle_theme", "Theme"),("q", "quit", "Back to console"), ("ctrl+f", "focus_search", "Search"),
                ("ctrl+r", "refresh", "Refresh"), ("escape", "quit", "Console")]
    VIEWS = ("Dashboard", "Evidence", "Findings", "References", "Memory", "Jobs", "Activity",
             "Program", "Accounts", "Providers", "Policies", "Plugins", "Settings", "Diagnostics", "AI usage", "Models", "Passages", "Recovery", "Notifications", "Comments", "Schedules")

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
                yield Static("Ctrl+P commands   •   Ctrl+E edit selected finding or recover draft   •   Esc console", id="hint", markup=False)
        yield Footer()

    def on_mount(self):
        theme = self.controller.w.config("theme", "textual-dark")
        if theme in self.available_themes:
            self.theme = theme
        self.refresh_records()
        self.previous_unread = team.unread(self.controller.w)
        self.set_interval(1, self.poll)

    def poll(self):
        self.controller.poll_jobs()
        scheduler = getattr(self.controller, "scheduler", None)
        if scheduler:
            scheduler.tick(self.controller.w)
        unread = team.unread(self.controller.w)
        if len(self.screen_stack) > 1:
            return
        if unread > self.previous_unread:
            self.notify(f"{unread} unread notifications")
            if self.view in ("Notifications","Jobs","Schedules","Comments"):
                self.refresh_records()
        self.previous_unread = unread
        self.update_status()

    def update_status(self):
        if len(self.screen_stack) > 1:
            return
        counts = desk.metrics(self.controller.w)
        state = f"{len(self.controller.job_list())} jobs   {team.unread(self.controller.w)} unread"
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
            if self.view == "Notifications":
                records = self.controller.rows("SELECT * FROM alerts ORDER BY seen,id DESC LIMIT 100")
                rows = [(r["id"],r["topic"] if r["seen"] else "* "+r["topic"],r["message"]) for r in records]
            elif self.view == "Comments":
                records = team.comments(workspace)
                rows = [(r["id"],f"Finding {r['finding']} / {r['author']}", "Resolved" if r["resolved"] else
                         "Open" if r["current"] else "Older version") for r in records]
            elif self.view == "Schedules":
                records = self.controller.rows("SELECT * FROM scheduled_checks")
                rows = [(r["source"],f"{r['minutes']} min",r["last_result"] or "Waiting") for r in records]
            elif self.view == "Recovery":
                records = self.controller.rows("SELECT slot,changed FROM editor_drafts ORDER BY changed DESC")
                rows = [(r["slot"], "Finding " + str(r["slot"]) if r["slot"] else "New finding", r["changed"]) for r in records]
            elif self.view == "AI usage":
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
                records = self.controller.job_list()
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
                        "Plugins": lambda: plugins.catalog(workspace),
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

    def get_system_commands(self, screen):
        yield from super().get_system_commands(screen)
        if screen is self.screen_stack[0]:
            yield SystemCommand("New report", "Open a full-screen draft", self.action_new)
            yield SystemCommand("Edit report", "Edit the selected finding or recovery copy", self.action_edit)
            yield SystemCommand("Compare evidence", "Compare two saved entries", self.action_compare)
            yield SystemCommand("Cycle workspace theme", "Save the next theme", self.action_cycle_theme)
            for name in self.VIEWS:
                yield SystemCommand("Open " + name, "Workspace view", lambda n=name: self.open_view(n))
            for cmd in ("backup","restore","jobs","doctor","updates","policy schedule","audit","alert settings","remind","email count","versions","plugin install","plugin update","plugin rollback","plugin revoke","plugin run","plugin remove","review copy","review reply","review import","comment"):
                yield SystemCommand(cmd.title(), "Continue in the console", lambda c=cmd: self.exit(c))

    def open_view(self, name):
        self.query_one("#view-" + str(self.VIEWS.index(name)), Button).press()

    def action_cycle_theme(self):
        themes = ["textual-dark", "textual-light", "nord", "dracula"]
        self.theme = themes[(themes.index(self.theme)+1)%len(themes)] if self.theme in themes else themes[0]
        self.controller.w.setting("theme", self.theme)
        self.notify(self.theme)

    def editor_closed(self, item):
        self.refresh_records()
        if item:
            self.notify(f"Saved finding {item}")

    def action_new(self):
        self.push_screen(Editor(self.controller.w), self.editor_closed)

    def selected(self):
        index = self.query_one("#records", DataTable).cursor_row
        return self.records[index] if 0 <= index < len(self.records) else None

    def action_edit(self):
        row = self.selected()
        if self.view not in ("Findings", "Recovery") or not row:
            self.notify("Select a row in Findings or Recovery first.")
            return
        self.push_screen(Editor(self.controller.w, row.get("id", row.get("slot")) or None), self.editor_closed)

    def action_compare(self):
        row = self.selected() if self.view == "Evidence" else None
        self.push_screen(Compare(self.controller.w, row["id"] if row else ""))

    def action_focus_search(self):
        self.query_one("#query", Input).focus()

    def action_refresh(self):
        self.refresh_records()

    def action_quit(self):
        self.exit()
