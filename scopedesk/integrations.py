"""Public policy references and metadata for the researcher's own repositories."""
import difflib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit

from . import context
from .core import label, require


def public_url(url):
    parsed = urlsplit(url)
    require(parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.password
            and parsed.port in (None, 443) and not parsed.fragment and not parsed.query,
            "Use a public HTTPS documentation URL without credentials, query or fragment")
    host = parsed.hostname.lower()
    require("." in host and not host.endswith((".local", ".internal", ".localhost", ".invalid")),
            "Use a public documentation host")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        require(bool(re.fullmatch(r"[a-z0-9.-]+", host)), "Invalid public host")
    else:
        require(address.is_global, "Private network addresses are unsupported")
    return url


def firecrawl(url, timeout=30):
    public_url(url)
    key = os.environ.get("FIRECRAWL_API_KEY")
    require(key, "Set FIRECRAWL_API_KEY in the environment")
    conn = http.client.HTTPSConnection("api.firecrawl.dev", timeout=timeout)
    try:
        conn.request("POST", "/v2/scrape", json.dumps({"url": url, "formats": ["markdown"],
                     "onlyMainContent": False, "maxAge": 0}), {"Content-Type": "application/json", "Authorization": "Bearer " + key})
        response = conn.getresponse()
        require(response.status == 200, f"Documentation service returned HTTP {response.status}")
        raw = response.read(1_000_001)
        require(len(raw) <= 1_000_000, "Documentation response exceeds limit")
        data = json.loads(raw)
        require(data.get("success") is True, "Documentation retrieval failed")
        content = data["data"]["markdown"].strip()
        require(content and len(content) <= 40000 and "\x00" not in content, "Use a policy under 40,001 characters")
        return content
    finally:
        conn.close()


def fetch_source(kind, origin, timeout=30):
    require(kind in ("local", "firecrawl"), "Choose local or firecrawl")
    return context.read_document("policy", origin) if kind == "local" else firecrawl(origin, timeout)


def subscribe(workspace, kind, origin, title, content):
    require(kind in ("local", "firecrawl"), "Unknown policy source")
    origin = str(Path(origin).expanduser().absolute()) if kind == "local" else public_url(origin)
    # Nested SQLite contexts would commit a partial import. One transaction covers both records.
    import hashlib
    title = label(title)
    require(len(title) <= 160, "Use a title under 161 characters")
    require(content and len(content) <= 40000 and "\x00" not in content, "Invalid policy text")
    digest = hashlib.sha256(("policy\0" + content).encode()).hexdigest()
    with workspace.db:
        workspace.db.execute("INSERT OR IGNORE INTO documents(kind,title,content,digest) VALUES('policy',?,?,?)",
                             (title, content, digest))
        doc_id = workspace.db.execute("SELECT id FROM documents WHERE digest=?", (digest,)).fetchone()[0]
        workspace.db.execute("INSERT INTO policy_sources(kind,origin,title,document) VALUES(?,?,?,?) "
                             "ON CONFLICT(kind,origin) DO UPDATE SET title=excluded.title,document=excluded.document,"
                             "checked=CURRENT_TIMESTAMP", (kind, origin, title, doc_id))
        workspace.db.execute("UPDATE scheduled_checks SET last_result=NULL,last_hash=NULL WHERE source IN "
                             "(SELECT id FROM policy_sources WHERE kind=? AND origin=?)",(kind,origin))
        workspace.event("saved policy revision", doc_id)
    return doc_id


def policies(workspace):
    return [dict(row) for row in workspace.db.execute("SELECT * FROM policy_sources ORDER BY id")]


def policy_diff(workspace, source, content):
    before = context.document(workspace, source["document"])["content"]
    return {"changed": before != content, "source": source["id"],
            "diff": "\n".join(list(difflib.unified_diff(before.splitlines(), content.splitlines(),
                              fromfile="saved", tofile="retrieved", lineterm=""))[:100])}


def github_owned(repository):
    require(bool(re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", repository)) and repository.split("/")[1] not in (".",".."), "Use owner/repository")

    def api(path):
        try:
            result = subprocess.run(["gh", "api", "--hostname", "github.com", path],
                                    capture_output=True, text=True, timeout=15, check=False)
        except (FileNotFoundError,subprocess.TimeoutExpired) as exc:
            raise ValueError("Install GitHub CLI and run gh auth login first") from exc
        require(result.returncode == 0, "GitHub request failed. Check gh auth status and repository access.")
        require(len(result.stdout) <= 1_000_000, "GitHub response exceeds limit")
        return json.loads(result.stdout)

    identity = api("user")["login"]
    require(repository.split("/")[0].casefold() == identity.casefold(), "Choose a repository owned by your signed-in account")
    info = api("repos/" + repository)
    require(info["owner"]["login"].casefold() == identity.casefold(), "Repository owner changed")
    return {key: info.get(key) for key in ("full_name", "html_url", "private", "default_branch", "open_issues_count", "pushed_at")}


def repository_action(w,repository,action,params,approved=False):
    """Only selected GitHub operations on the authenticated user's own repository."""
    from .audit import guard
    from .formats import clean
    from urllib.parse import quote
    import base64
    guard(w,"github",approved)
    require(action in ("info","issues","docs","branch","issue","draft","review"),"Unknown operation")
    info = github_owned(repository)
    require(info["full_name"].casefold()==repository.casefold(),"Repository mismatch")
    base = info["default_branch"]
    if action=="info":
        return info
    suffix = {"issues":"issues?state=all&per_page=30","docs":"readme","issue":"issues",
              "draft":"pulls","branch":"branches/"+quote(base,safe="")}
    body = None
    if action in ("issue","draft"):
        require(info["private"] is True,"Only private repositories permit changes")
        title = label(params["title"])
        require(title==clean(title) and len(title)<=120 and "\n" not in title,"Remove sensitive title text")
        body = {"title":title}
        if action=="draft":
            head = params["head"]
            require(head!=base and re.fullmatch(r"[\w-]+(?:/[\w-]+)*",head),"Choose an existing non-default branch")
            body.update(base=base,head=head,draft=True)
    if action=="review":
        key = params["number"]
        require(type(key)==int and key>0,"Invalid pull request")
        suffix[action]=f"pulls/{key}/files?per_page=30"
    cmd = ["gh","api","--hostname","github.com","repos/"+repository+"/"+suffix[action]]
    if body:
        cmd.extend(["--method","POST","--input","-"])
    try:
        result = subprocess.run(cmd,input=json.dumps(body) if body else None,capture_output=True,
                                text=True,timeout=20,check=False)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("GitHub timed out. Check remote state before retrying.") from exc
    require(result.returncode==0 and len(result.stdout)<=1_000_000,"GitHub request failed or too large")
    data = json.loads(result.stdout)
    if action=="docs":
        require(data["encoding"]=="base64","Expected a text README")
        content = base64.b64decode(data["content"]).decode("utf8")
        require(0<len(content)<=40000,"README exceeds limit")
        return "\n".join(clean(line) for line in content.splitlines())
    if action=="issues":
        return [dict(number=i["number"],title=clean(i["title"]),state=i["state"]) for i in data
                if "pull_request" not in i]
    if action=="review":
        return [dict(file=clean(i["filename"]),status=i["status"],
                     patch=[clean(line) for line in i.get("patch","").splitlines()][:100]) for i in data]
    if action=="branch":
        return {"branch":base,"protected":data["protected"]}
    with w.db:
        w.event("created GitHub "+action,data["number"])
    return {"number":data["number"]}
