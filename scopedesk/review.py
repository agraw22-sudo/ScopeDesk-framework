"""Review the completeness and consistency of existing records."""
from .formats import EXTENSIONS
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from . import history, inbox, desk
from .core import FIELDS, Workspace, require


def check(workspace, item):
    report = workspace.report(item)
    missing = [field for field in FIELDS if not report[field].strip()]
    warnings = []
    if not report["evidence"]:
        warnings.append("No evidence attached")
    expected = " ".join(report["expected"].casefold().split())
    observed = " ".join(report["observed"].casefold().split())
    if expected and expected == observed:
        warnings.append("Expected and observed descriptions agree")
    related = history.related(workspace, item)
    if related:
        warnings.append("Other drafts cite the same evidence. Check for duplicate reports.")
    placeholders = {"todo", "tbd", "unknown", "n/a", "pending", "test", "-"}
    weak = [field for field in FIELDS if report[field].strip().casefold() in placeholders]
    if weak:
        warnings.append("Placeholder text in " + ", ".join(weak))
    if report["evidence"] and all(e.get("body_bytes") is None for e in report["evidence"]):
        warnings.append("Attached evidence has no recorded response body lengths")
    if report["status"] == "Verified" and not report.get("reviewer"):
        warnings.append("Verified record has no reviewer alias")
    same_title = workspace.db.execute("""
        SELECT id FROM findings WHERE id<>? AND
        lower(trim(json_extract(data, '$.title')))=lower(trim(?)) LIMIT 10
        """, (item, report["title"])).fetchall()
    return {"completeness / 100": desk.quality(report), "finding": item, "status": report["status"], "missing": missing,
            "review flags": warnings, "placeholder fields": weak,
            "assessment": "Documentation checks only. A complete draft still needs human verification.", "shared evidence": related,
            "similar titles": [row[0] for row in same_title]}


def folder_preview(workspace, directory):
    require(workspace.config("scope"), "Set up scope before importing reports")
    require(directory.is_dir(), "Select a directory containing report exports")
    batches = {}
    results = []
    size = 0
    for path in directory.iterdir():
        if path.is_symlink() or path.suffix.lower() not in EXTENSIONS or not path.is_file():
            continue
        require(len(results) < 100, "Select a folder with at most 100 reports")
        size += path.stat().st_size
        require(size <= 64 * 1024**2, "Folder exceeds 64 MiB. Split the reports into smaller batches.")
        result = {"file": path.name}
        results.append(result)
        try:
            batch = inbox.preview(workspace, path)
        except (OSError, ValueError, RecursionError):
            result["status"] = "Skipped: unreadable, malformed or over the file limit"
            continue
        result["outside scope"] = batch.skipped
        if not batch.counts:
            result["status"] = "No eligible records"
            continue
        if batch.digest in batches or workspace.db.execute(
                "SELECT 1 FROM imports WHERE digest=?", (batch.digest,)).fetchone():
            result["status"] = "Already included"
            continue
        result["entries"] = sum(batch.counts.values())
        batches[batch.digest] = batch
    return results, list(batches.values())


def practice():
    """Exercise the same importer and reviewer in a disposable local workspace."""
    with TemporaryDirectory() as directory:
        root = Path(directory)
        workspace = Workspace(root)
        try:
            url = "https://training.invalid/status"
            workspace.authorize(dict(program="Local exercise", authorization="Synthetic records",
                                     restrictions="Training only", allow=[url], exclude=[], methods=["GET"]))
            alert = dict(pluginid="demo", alert="Training example", riskcode="0",
                         instances=[{"uri": url}, {"uri": url}, {"uri": "https://outside.invalid/"}])
            path = root / "sample.json"
            path.write_text(json.dumps({"site": [{"alerts": [alert]}]}), encoding="utf-8")
            results, batches = folder_preview(workspace, root)
            added = inbox.commit_many(workspace, batches)
            group = inbox.page(workspace)[0]
            data = inbox.draft(workspace, group["id"])
            data["expected"] = data["observed"] = "The status page loads."
            item = workspace.save(data, [])
            return {"exercise": "Synthetic records in a temporary workspace", "files": results,
                    "new groups": added, "review": check(workspace, item)}
        finally:
            workspace.db.close()
