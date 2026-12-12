"""Full screen draft editing and comparison of saved metadata."""
import sqlite3

from rich.text import Text
from textual import on
from textual.screen import Screen
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Button, DataTable, Footer, Input, Label, Static, TextArea

from .core import FIELDS, require
from .recovery import Draft


class Editor(Screen):
    BINDINGS = [("ctrl+s", "save", "Save report"), ("escape", "leave", "Keep draft and close")]
    DEFAULT_CSS = """
    Editor { padding: 1 2; }
    Editor TextArea { height: 5; margin-bottom: 1; }
    Editor #field-0 { height: 3; }
    Editor Horizontal { height: 3; }
    Editor #message { height: 2; color: $warning; }
    Editor Button { margin-right: 1; }
    """
    def __init__(self, workspace, item=None):
        super().__init__()
        self.draft = Draft(workspace, item)
        self.dirty = False
        self.armed = False

    def compose(self):
        title = f"Edit finding {self.draft.item}" if self.draft.item else "New finding"
        yield Label(title + "   •   Saving resets review to Hypothesis")
        with VerticalScroll():
            for i, key in enumerate(FIELDS):
                yield Label(key[0].upper() + key[1:])
                yield TextArea(self.draft.fields[key], id=f"field-{i}", tab_behavior="focus")
            yield Label("Evidence IDs separated by spaces")
            yield Input(value=self.draft.links, id="links")
        yield Static("Recovered unsaved edits" if self.draft.revision else "Use Tab to move between fields.",
                     id="message", markup=False)
        with Horizontal():
            yield Button("Save report", id="save", variant="success")
            yield Button("Keep draft", id="keep")
            yield Button("Discard edits", id="discard", variant="error")
        yield Footer()

    def on_mount(self):
        self.set_interval(2, self.checkpoint)
        self.query_one("#field-0").focus()

    @on(TextArea.Changed)
    @on(Input.Changed)
    def changed(self):
        self.dirty = True
        self.armed = False

    def checkpoint(self, force=False):
        if not force and not self.dirty:
            return True
        try:
            for i, key in enumerate(FIELDS):
                self.draft.fields[key] = self.query_one(f"#field-{i}", TextArea).text
            self.draft.links = self.query_one("#links", Input).value
            self.draft.checkpoint()
            self.dirty = False
            if self.draft.revision:
                self.query_one("#message", Static).update("Recovery copy saved in this workspace")
            return True
        except (OSError, sqlite3.Error, ValueError) as error:
            self.query_one("#message", Static).update(str(error))
            return False

    def action_leave(self):
        if self.checkpoint(True):
            self.dismiss()

    def action_save(self):
        if self.checkpoint(True):
            try:
                item = self.draft.save()
            except (OSError, sqlite3.Error, ValueError) as error:
                self.query_one("#message", Static).update(str(error))
                return
            self.dismiss(item)

    @on(Button.Pressed)
    def clicked(self, event):
        event.stop()
        if event.button.id == "save":
            self.action_save()
        elif event.button.id == "keep":
            self.action_leave()
        elif event.button.id == "discard":
            if not self.armed:
                self.armed = True
                self.query_one("#message", Static).update("Press Discard edits again to remove this recovery copy.")
            else:
                self.draft.discard()
                self.dismiss()


def comparison(workspace, left, right):
    require(left != right, "Select two different evidence IDs")
    rows = []
    for key in (left,right):
        require(0 < key < 2**63, "Invalid ID")
        row = workspace.db.execute("""SELECT e.*,s.alias,s.role FROM evidence e
            JOIN sessions s ON s.id=e.session WHERE e.id=?""", (key,)).fetchone()
        require(row, f"Unknown evidence ID {key}")
        rows.append(row)
    result = []
    for field in ("alias","role","method","url","status","body_bytes","body_tag","digest","entry"):
        a,b = (r[field] for r in rows)
        state = "Unknown" if a is None or b is None else "Same" if a == b else "Different"
        result.append((field, state, a, b))
    return result


class Compare(Screen):
    BINDINGS = [("escape", "close", "Back")]
    DEFAULT_CSS = """
    Compare { padding: 1 2; }
    Compare Horizontal { height: 3; }
    Compare Input { width: 1fr; }
    Compare DataTable { height: 1fr; }
    Compare Static { height: 3; }
    """
    def __init__(self, workspace, first=""):
        super().__init__()
        self.workspace = workspace
        self.first = first

    def compose(self):
        yield Label("Compare evidence   •   Enter two saved IDs")
        with Horizontal():
            yield Input(str(self.first), placeholder="Left ID", id="left", type="integer")
            yield Input(placeholder="Right ID", id="right", type="integer")
            yield Button("Compare", variant="primary")
        yield DataTable(cursor_type="row", zebra_stripes=True)
        yield Static("Missing values are marked Unknown. Scroll horizontally to see long fields.", id="result", markup=False)
        yield Footer()

    def action_close(self):
        self.dismiss()

    @on(Button.Pressed)
    @on(Input.Submitted)
    def compare(self, event):
        event.stop()
        table = self.query_one(DataTable)
        table.clear(columns=True)
        status = self.query_one("#result", Static)
        try:
            left, right = [int(self.query_one("#"+key, Input).value) for key in ("left","right")]
            rows = comparison(self.workspace, left, right)
        except ValueError as error:
            status.update(str(error))
            return
        table.add_columns("Field", "Comparison", f"E{left}", f"E{right}")
        for field, state, a, b in rows:
            table.add_row(field, Text(state, style="bold yellow" if state=="Different" else ""),
                          Text(str(a) if a is not None else "—"), Text(str(b) if b is not None else "—"))
        status.update(f"{sum(r[1]=='Different' for r in rows)} fields differ. Missing values are unknown.")
