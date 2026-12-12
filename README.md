# ScopeDesk

Keep captures, test-account roles and report drafts in one research workspace. ScopeDesk helps you compare recorded behavior, check the evidence behind a finding and prepare a report you can stand behind.

Version 0.6 adds a full-screen terminal interface, filtered evidence search, local research search, a queue for background work and policy revision tracking. AI review works with OpenAI, Anthropic, Gemini, OpenRouter and local OpenAI-compatible servers.

## Install and start

Use Python 3.10 or newer. Python 3.12 supports all features, including encrypted workspaces.

On Windows, open PowerShell in the extracted project folder. The folder must contain `pyproject.toml` and `scopedesk`.

```powershell
git clone https://github.com/agraw22-sudo/ScopeDesk-framework.git
Set-Location ScopeDesk-framework
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".[full]"
.\.venv\Scripts\python.exe -m scopedesk --tui
```

You can also run `install.ps1`, then double-click **Start ScopeDesk.cmd**. If script execution is restricted, use the commands above. An installed application must be launched with the same Python interpreter used for installation.

On Linux or WSL, run these commands from the project folder.

```sh
sh install.sh
.venv/bin/python -m scopedesk --tui
```

Use `--workspace` to give each project its own directory. Workspaces default to `~/.scopedesk/default`. Existing workspaces gain the new tables and indexes when opened. Keep a backup before upgrading.

```powershell
.\.venv\Scripts\python.exe -m scopedesk --tui --workspace "$HOME\research\program-one"
```

The numbered menu still runs with the standard library alone. Start it with `python -m scopedesk --console`. If Textual is missing, `--tui` opens that menu and prints the install command. Use `--doctor` to check the interpreter and dependencies, and `--version` to confirm the release.

### Portable Windows package

`tools/build_windows.py` builds `dist/ScopeDesk-0.6-Windows.zip` with an unsigned x64 launcher, Python 3.12.10 and Windows dependency wheels. Extract the whole ZIP and open `ScopeDesk.exe` or `Start.cmd`. Keep the runtime files beside the launcher. The portable app opens the full-screen interface by default.

The included `Install.ps1` optionally copies it to `%LOCALAPPDATA%\ScopeDesk` and adds a desktop shortcut. Workspaces stay under your user profile. GitHub Actions built the package and passed its native Windows smoke tests. The installer shortcut and manual Windows Terminal rendering still need a hands-on check. Download the tested ZIP from the Artifacts section of [the verification run](https://github.com/agraw22-sudo/ScopeDesk-framework/actions/runs/49004402899). See [TESTED.md](TESTED.md) for the full verification notes.

## The full-screen workspace

Use the sidebar to open Dashboard, Evidence, Findings, References, Memory, Jobs, Activity, Program, Accounts, Providers, Policies, Plugins, Settings or Diagnostics. Select a row to read its details. The detail panel scrolls. Press **Ctrl+F** to focus the search field, **Ctrl+R** to refresh and **Esc** to return to the console menu.

Evidence supports filters such as `status:200 role:reader method:GET`. Memory searches saved documents, finding text and private research notes. Search stays local. It uses text matching and ranking by term frequency, with extra weight for titles.

Type a command beginning with `:` in the search field to open a console workflow. For example, `:edit` opens the report editor, `:capture` imports a HAR entry, `:validate 1` opens the review queue and `:export 1` exports a report. These actions continue in the numbered console. Type `tui` there to reopen the interface.

## Start with a local exercise

```powershell
.\.venv\Scripts\python.exe -m scopedesk --practice
```

The exercise imports synthetic records into a temporary workspace and checks a draft. To try a real loopback HTTP exchange, run `python examples/lab.py first-run`. This starts a local server, records one response and writes scope, HAR and role-rule files into a new `first-run` directory.

In ScopeDesk, load that scope, create a session with an account alias and role, then import entry `0` from the HAR. Create a finding, attach the evidence and compare it with the documented role rules. The example returns a matching status. Review the original response before drawing a security conclusion from a status code.

## Useful commands

Use these at the numbered console. Replace finding and job numbers with IDs from your workspace.

| Command | What it does |
| --- | --- |
| `dashboard` | Show counts and review decisions |
| `search status:200 role:reader` | Filter evidence by status, role, account, method, session, ID and words in the URL |
| `recall checkout` | Search documents, findings and private notes together |
| `add doc` / `docs` | Save or search a sanitized reference |
| `import` / `import folder` | Preview existing Burp issues XML or ZAP traditional JSON reports |
| `inbox` | Search imported summaries and start a hypothesis |
| `edit` / `show finding 1` | Create, edit or read a report |
| `check 1` | Check missing fields, placeholder text, duplicate titles and evidence coverage |
| `notes for 1` | Read or add private notes and see findings using the same evidence |
| `validate 1` | Record a human review decision |
| `export 1` | Review and export Markdown, JSON, HTML or PDF |
| `provider` / `ai fallback` | Configure a primary model and optional fallback |
| `ai review 1` / `ask <question>` | Ask about material you select and approve |
| `draft 1` / `write report 1` | Review proposed summary or report edits before saving |
| `ollama` | Choose a model from the local Ollama service |
| `save chats` / `chats` | Toggle saved chat history or reopen a conversation |
| `queue folder` / `process` | Queue report parsing or an evidence metadata summary |
| `jobs` / `collect 2` / `cancel 2` | List tasks, collect a result or cancel a task that has not started |
| `policy add` / `policy sync` | Subscribe to a policy file or public policy page and compare revisions |
| `policy watch` | Toggle policy comparison when opening this workspace |
| `github` | Read metadata for a repository owned by your signed-in GitHub account |
| `plugins` / `doctor` | Inspect installed review plugins or check dependencies |
| `cvss` / `vault` | Calculate CVSS 3.1 or create an encrypted workspace copy |

At most eight jobs can remain uncollected. The worker setting controls concurrency when you open a workspace. Workers parse snapshots, while the interface owns database writes. Import results require review before saving. With one completed job, `jobs` collects it directly. With several jobs, use `collect <id>`. Collect or cancel jobs before switching workspaces. Queues remain in memory for the current process.

## Policy references

Use `policy add`, choose `local` or `firecrawl`, and supply a file path or public HTTPS policy URL. Review the retrieved text before saving it. Firecrawl needs `FIRECRAWL_API_KEY` in the environment and may consume service credits.

`policy sync` compares subscribed sources with their saved versions. It shows up to 100 lines of the diff and asks before keeping a changed version. Earlier versions remain available under References. Accepted policy revisions never rewrite the authorized scope. Reassess program rules before continuing research.

`policy watch` enables the same check each time the workspace opens. It starts disabled. Remote checks still ask before contacting Firecrawl. There is no periodic check while the app is closed. A scraped copy may omit details, so check the original program page too.

## AI configuration and privacy

Set the matching API key in the shell that starts ScopeDesk. [.env.example](.env.example) lists the variable names. The app does not automatically read `.env` files. For a local server, configure its port under **Local**. Ollama uses `127.0.0.1:11434`.

Before each request, ScopeDesk displays the exact packet and every configured destination. Fallback uses the same approved packet after connection failures, HTTP 408, 429 or selected server errors. Authentication errors stop the request. The reply identifies the actual provider, and saved conversations record provider changes.

Model input includes selected references, an optional finding, workspace status counts and up to three recent exchanges. Packets are limited to 48 KB. Private notes stay out of AI packets. Search results are never automatically sent. Supplied content is treated as untrusted data in model instructions. Models can still make mistakes, so review every claim and citation.

Saved chats start disabled. Turning chat saving off keeps earlier conversations. Model notes stay unverified. Report edits require approval and reset the review decision to Hypothesis. The report editor rejects changes to impact, severity, CWE, CVSS justification and reproduction steps when an AI proposes an edit.

## Evidence and reports

Set authorization, exact permitted URLs, exclusions and allowed methods before importing evidence. Use aliases for approved test accounts and separate browser profiles for their sessions. ScopeDesk stores URL, method, status, alias, role, file hash and entry index. When a response body is present, it also stores its byte length and a workspace-specific fingerprint. Keep original HAR files private.

Report imports keep summary metadata and occurrence counts. Scope filtering for imported report summaries checks URLs. Method restrictions are checked when attaching a HAR entry. Folder imports skip symlinks, malformed files and duplicate copies, with limits of 100 reports and 64 MiB per folder.

Findings move through Hypothesis, Candidate, Verified, Inconclusive or False positive after human review. A completeness score measures documentation coverage. Check reproduction, impact and original evidence yourself before recording Verified. Reports include limitations and the current review status. Exports create a new file and require review. PDF uses standard Latin fonts.

## Storage and extensions

Default workspaces and exported reports are plain files. Use `vault` to create an encrypted copy in a new directory. Vaults need Python 3.11+ with SQLite serialization and the full extras. AES-GCM encrypts each snapshot with a scrypt-derived key. Each save rewrites the encrypted database, so large workspaces need more memory and write time. Open one instance per vault, keep the passphrase safe and back up after closing. Original sources and exports keep their separate protection.

The plugin catalog lists installed Python entry points under `scopedesk.review`. A plugin receives a report snapshot and returns a JSON-compatible result. You approve execution of an installed plugin. Plugins run with your user permissions, so inspect their code before installation. An online plugin store and automatic plugin installation are still pending.

The GitHub view requires GitHub CLI and `gh auth login`. It checks the signed-in account before reading repository metadata. Repository editing and publishing from inside ScopeDesk are still pending.

## Development

```sh
python -m pip install '.[full]'
python -m unittest discover -s tests -v
python benchmark.py
python tools/build_windows.py
```

AI, Firecrawl and GitHub adapter tests use simulated service responses. See [TESTED.md](TESTED.md) for what has actually run and the remaining verification work.

[MIT license](LICENSE)
