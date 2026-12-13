# ScopeDesk

Keep captures, test-account roles and report drafts in one research workspace. ScopeDesk helps you compare recorded behavior, check the evidence behind a finding and prepare a report you can stand behind.

## ScopeDesk 0.9 · Review and integrations

Back up your workspace **before opening it**. Use the full install below for encrypted review files, signed checklists and PDF support. Existing workspaces bind to the first local account that opens them in 0.9. Keep the backup for downgrades and moves to a different account. New history tables can increase disk use.

### Pass a report to a reviewer

1. Run `review copy`, select the report and inspect every field. Confirm, then choose a long, unique passphrase and a new output file. This includes report text and evidence IDs. Remove any sensitive details first.
2. Give the reviewer the file and send the passphrase separately. They can run `python -m scopedesk --reply` without opening the owner's database. They can read that snapshot and write an encrypted reply. Anyone with the passphrase can do the same. Verify identity separately.
3. Use `review import` and confirm the comment. Changed reports and repeated replies are rejected. Use `comment`, `comments`, `resolve 1` and `versions` for local work. Versions shows up to 20 snapshots taken at save and review since upgrading. Comments never approve disclosure. Review the final export yourself. ScopeDesk has no automatic submission.

### Checklist permissions

`plugins` lists editorial, handoff and classification checklists. Run `plugin install`, choose `editorial`, enter release `1`, review its field list and type `YES`. Try `plugin run` and `plugin update` to release 2. Use `plugin rollback` for an older allowed release. `plugin remove` drops permission. `plugin revoke` also blocks reinstallation of the active version in this workspace.

The registry ships with the app. ScopeDesk checks the embedded Ed25519 signature, API version and field list on installation and use. Packages declare zero dependencies. Only the fixed empty-field check can run, with at most 13 fields. No plugin code, credentials, network or file operations are available to a checklist. The built-in status view remains. Third-party Python entry points may appear in diagnostics but cannot run. There is no arbitrary-code sandbox, online marketplace, background plugin process or OS resource controller. Signatures cover the manifests only. Trust in the bundled public key depends on obtaining an intact application.

### Reports

Use `import` or `import folder` after setting exact permitted URLs. Use `imports` for saved digests and counts. The inbox stores unverified summaries. Repeated files are skipped and matching groups within a source share an entry. Only exact approved URL references qualify. Local source paths and opaque component identifiers are skipped.

| Input | Accepted profile |
| --- | --- |
| XML or JSON | Burp issues XML, ZAP traditional JSON or JSON with `format` equal to `scopedesk-summary-1` and a `records` array of objects using the four CSV keys |
| CSV | UTF-8 header `rule,title,asset,severity` |
| SARIF 2.1.0 | Results with ruleId, message.text and physicalLocation.artifactLocation.uri |
| CycloneDX JSON 1.4–1.7 | Vulnerabilities with id and affects[].ref matching permitted URLs |
| Markdown or PDF | Heading `ScopeDesk Report` followed by four labelled lines as below. Use trusted text PDFs only, under 2 MB and up to 20 pages. Each page needs a heading. No OCR. |

```text
ScopeDesk Report
rule: DOC-1
title: Example record
asset: https://example.invalid/record
severity: Low
```

These are narrow input profiles. Exported reports have different layouts. Redaction of common secret and email patterns in imported titles and rule IDs is best effort. Check the input yourself. PDF text extraction runs locally without a hardened parser sandbox.

### Notifications and policy checks

- `policy schedule` accepts a saved source ID and 5–10080 minutes. Enter 0 to disable. Checks run while the full-screen view is open, starting when due. Recurring Firecrawl reads require approval and may consume credits. `schedules` shows the last result. Changes and failures raise alerts. Use `policy sync` to review the diff and decide whether to accept it. Scope stays unchanged.
- `remind` schedules a UTC date. Due reminders are processed on workspace open and when running `alerts`. Use `read alert 1` to acknowledge and `alert settings` to mute optional topics. Permission alerts remain on.
- `email count` previews the recipient and sends only the unread count after approval. Configure `SCOPEDESK_SMTP_HOST`, `SCOPEDESK_SMTP_USER` (your email address) and `SCOPEDESK_SMTP_PASSWORD` through your environment. Requires TLS on port 465. Never commit credentials.
- `audit` checks the SHA-256 chain of activity rows and prints a checkpoint. Save checkpoints independently. The chain starts with the existing history on upgrade. A database writer can replace the entire chain or restore an older copy. Use OS file permissions and the encrypted vault. The local owner check uses a Unix UID or Windows account name and does not authenticate users across machines.

### GitHub

Use `gh auth login` and then `github`. Approve one operation at a time for a repository owned by that account. Try `info`, `branch` (default branch protection), `issues` (up to 30 entries), `review` (first 30 changed files, up to 100 patch lines per file) or `docs` (preview the README and confirm saving a reference). Review snippets manually. Redaction may miss secrets. References may be used as AI context, so check them before saving.

For private repositories only, `issue` opens a title-only issue and `draft` opens a draft pull request from an existing branch to the default branch. Review the branch and title first. These operations can notify collaborators or trigger repository workflows. No commits, merges, protection changes, issue closures or repository administration are performed.

## Workspace controls


Write and recover a report without leaving the full-screen workspace. Use the full install below, then start with `--tui`. Existing workspaces gain recovery and job tables on first open.

| Shortcut | Action |
| --- | --- |
| Ctrl+P | Search commands, open a view or start a console workflow |
| Ctrl+N | Start a report or reopen the unsaved new report |
| Ctrl+E | Edit the selected row in Findings or Recovery |
| Tab / Shift+Tab | Move between fields in the editor |
| Ctrl+S | Save the report, attach the listed evidence IDs and reset its status to Hypothesis |
| Esc in the editor | Keep a recovery copy and return to the workspace |
| Ctrl+D | Compare two saved evidence IDs. Selecting an Evidence row fills the first ID. |
| F6 | Cycle and save a workspace theme (dark, light, Nord or Dracula) |

The comparison shows recorded metadata side by side. Unknown means a value was missing. A difference needs interpretation. The table scrolls horizontally for long URLs and fingerprints.

### Recover work and make backups

The editor checks for changes every two seconds and on Escape. A sudden exit can lose edits since the last successful checkpoint. Recovery holds one new draft and one draft per existing finding. The app rejects stale edits if another editor saved a newer version. Use **Discard edits** twice to remove the recovery copy. The console command `recovery` lists draft slots, with slot zero reserved for a new report.

Type `backup` at the console and choose a **new directory**. The snapshot includes saved records, draft recovery copies, job instructions and settings. An encrypted workspace produces an encrypted snapshot. Export files, original captures and system credentials are separate. Keep backup folders unchanged and separate from live workspaces.

Use `restore` with your own trusted backup and a new workspace path. ScopeDesk checks the checksum and database integrity, and asks for the passphrase for encrypted backups. Checksums catch corruption but cannot establish who made a backup. Open the restored folder with Workspace or `--workspace`. The current workspace stays open until you switch.

### Desktop options

- `updates` contacts the project's public GitHub file to compare the version on main with the installed version. Installation stays manual.
- `store key` stores or replaces one cloud AI provider key in Windows Credential Manager under `ScopeDesk/AI/<provider>`. It is shared across this user's ScopeDesk workspaces. Environment variables take priority. Remove the saved entry in Windows Credential Manager. The app never includes it in backups.
- `jobs` shows interrupted tasks. Use `resume 1` to rerun a saved task on the latest local files or `cancel 1` to remove it. A pending folder job stores the directory path. You can still review the import before saving records.

## Research memory and cited answers

You can now ask a question across saved references without picking document IDs first. Start with a sanitized workflow file under `add doc`. At the console, try the following.

| Command | Result |
| --- | --- |
| `find refund approval` | Rank passages locally by query word coverage. No model required. |
| `rag Who approves a refund?` | Preview up to five matching passages, then approve a request to the configured AI. |
| `remember Review meeting` | Save a private workspace note without attaching a finding. |
| `recall meeting` | Find notes, memories, documents and findings locally. |
| `index docs` | Build or replace the workspace vector index using an installed Ollama embedding model. |
| `semantic reimbursement` | Search using local embeddings plus word overlap. |
| `rag semantic Who approves a reimbursement?` | Select passages with Ollama and use the configured answer provider after preview. |

The Passages view supports word search. Use the AI usage and Models views to inspect previous requests. In the full-screen search box, prefix console commands with `:`.

**Sources and privacy.** Automatic retrieval uses references and current subscribed policies. A standalone policy added through `add doc` remains available for manual selection. Private notes, workspace memories, chat history and finding records stay out of automatic retrieval. Review the actual packet and destinations shown before sending. The first number in `D3@900` identifies document 3. The second is a zero-based character offset. Each passage covers up to 1,100 characters with 200 characters of overlap.

The two `rag` commands display claims only when the model supplies a valid passage ID and an exact quote of at least eight characters. Missing or malformed support is withheld. Check the quote yourself. A real quote can still be interpreted incorrectly. Ordinary chat uses the earlier citation checks.

**Optional semantic search.** Start Ollama on 127.0.0.1 port 11434 with an embedding model installed. Run `index docs` and enter its name. Indexing sends reference text to that service after confirmation. Semantic searches send the question to the same service. The answer provider can be remote. Up to 2,000 passage vectors are stored in workspace SQLite. Ranking scans the vectors locally. Rebuild after adding documents, revising a policy or changing the embedding model. Use `find` or `rag` without Ollama.

**Comparing models.** Use `prices` to enter USD per million input and output tokens for future requests. `usage` shows the latest 100 successful replies. `models` groups them by provider, model and task. Elapsed time includes fallback attempts. Cost estimates cover reported tokens on the successful call and omit discounts, failed calls and embedding costs. Missing usage or rates leave the estimate unknown. Metadata persists even when chat saving is off. The usage table excludes prompts and replies.

Use `rate 1` with the run ID, enter your confidence from 0 to 100, then check the answer against the sources and record yes or no. Repeating the command replaces that assessment. The Brier score averages squared differences between your confidence as a fraction and the verdict (yes = 1). Lower is better. It measures reviewer calibration on rated answers. Model comparisons depend on which tasks you reviewed.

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

`tools/build_windows.py` builds `dist/ScopeDesk-0.9-Windows.zip` with an unsigned x64 launcher, Python 3.12.10 and Windows dependency wheels. Extract the whole ZIP and open `ScopeDesk.exe` or `Start.cmd`. Keep the runtime files beside the launcher. The portable app opens the full-screen interface by default.

The included `Install.ps1` optionally copies it to `%LOCALAPPDATA%\ScopeDesk` and adds a desktop shortcut. Workspaces stay under your user profile. The [GitHub Actions runs](https://github.com/agraw22-sudo/ScopeDesk-framework/actions) include downloadable Windows builds under Artifacts after the runtime checks pass. The desktop shortcut and manual Windows Terminal rendering need a hands-on check.

## The full-screen workspace

Use the sidebar to open Dashboard, Evidence, Findings, References, Memory, Passages, AI usage, Models, Jobs, Activity, Program, Accounts, Providers, Policies, Plugins, Settings, Recovery or Diagnostics. Select a row to read its details. The detail panel scrolls. Press **Ctrl+F** to focus the search field, **Ctrl+R** to refresh and **Esc** to return to the console menu.

Evidence supports filters such as `status:200 role:reader method:GET`. Memory searches saved documents, finding text and private research notes including workspace memories. Search stays local. It uses text matching and ranking by term frequency, with extra weight for titles.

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
| `import` / `import folder` | Preview supported report summaries |
| `inbox` | Search imported summaries and start a hypothesis |
| `edit` / `show finding 1` | Create, edit or read a report |
| `check 1` | Check missing fields, placeholder text, duplicate titles and evidence coverage |
| `notes for 1` | Read or add private notes and see findings using the same evidence |
| `validate 1` | Record a human review decision |
| `export 1` | Review and export Markdown, JSON, HTML, CSV, plain text or PDF |
| `provider` / `ai fallback` | Configure a primary model and optional fallback |
| `ai review 1` / `ask <question>` | Ask about material you select and approve |
| `draft 1` / `write report 1` | Review proposed summary or report edits before saving |
| `ollama` | Choose a model from the local Ollama service |
| `save chats` / `chats` | Toggle saved chat history or reopen a conversation |
| `queue folder` / `process` | Queue report parsing or an evidence metadata summary |
| `jobs` / `collect 2` / `cancel 2` | List tasks, collect a result or cancel a task that has not started |
| `policy add` / `policy sync` | Subscribe to a policy file or public policy page and compare revisions |
| `policy watch` | Toggle policy comparison when opening this workspace |
| `github` | Review your repository or open an approved private issue or draft PR |
| `plugins` / `doctor` | Inspect installed review plugins or check dependencies |
| `cvss` / `vault` | Calculate CVSS 3.1 or create an encrypted workspace copy |

At most eight jobs can remain uncollected. The worker setting controls concurrency when you open a workspace. Workers parse snapshots, while the interface owns database writes. Import results require review before saving. With one completed job, `jobs` collects it directly. With several jobs, use `collect <id>`. Collect or cancel jobs before switching workspaces. Uncollected task instructions survive a restart. Worker progress and computed results stay in memory until exit.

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



## Development

```sh
python -m pip install '.[full]'
python -m unittest discover -s tests -v
python benchmark.py
python tools/build_windows.py
```

AI, Firecrawl and GitHub adapter tests use simulated service responses. See [TESTED.md](TESTED.md) for what has actually run and the remaining verification work.

[MIT license](LICENSE)
