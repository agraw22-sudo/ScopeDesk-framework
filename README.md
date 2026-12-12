# ScopeDesk

Did the viewer and the editor get the same response? ScopeDesk puts the two captures side by side so you can check what happened and write up what you found.

It works with HTTP archives (HAR) saved from your browser. Pick the entries you care about, give each test account a name, and compare the results against the rules you expect the app to follow. Everything runs locally unless you choose to send a draft to an AI provider.

## Run it

You'll need Python 3.10 or newer. The app runs straight from the source folder with the Python standard library.

**Windows** — download the ZIP from **Code → Download ZIP**, extract it, and double-click **Start ScopeDesk.cmd**. Or use PowerShell with Git installed.

```powershell
git clone https://github.com/agraw22-sudo/ScopeDesk-framework.git
Set-Location ScopeDesk-framework
py -3 -m scopedesk
```

**Linux or WSL**

```sh
git clone https://github.com/agraw22-sudo/ScopeDesk-framework.git
cd ScopeDesk-framework
python3 -m scopedesk
```

Type `q` to quit. Your work is saved in `~/.scopedesk/default`. Use `--workspace` to keep each project in a separate folder.

## ScopeDesk 0.5

For the full Windows setup, run these commands inside the project folder. Python 3.12 works with all the optional features.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".[full]"
.\.venv\Scripts\python.exe -m scopedesk
```

On Linux or WSL run `sh install.sh`, then `.venv/bin/python -m scopedesk`. The full install includes Rich, ReportLab, cvss and cryptography. With the standard library alone you can use the plain menu, reporting workflow and chat. Rich automatically switches to plain text for redirected output.

| At the prompt | What to expect |
| --- | --- |
| `dashboard` | Counts of findings by decision, sessions, evidence, unlinked entries, documents, saved conversations and inbox groups |
| `check 1` | A completeness score for finding 1. Filled fields contribute 70 points, evidence contributes 20 and distinct expected and observed descriptions contribute 10. The score measures documentation coverage. |
| `write report 1` | Ask the configured AI to edit the whole report. Review the proposed changes before accepting. Saving resets approval. The editor rejects edits to impact, reproduction steps, CWE, CVSS justification or severity. |
| `save chats` | Toggle local chat history. Saving starts disabled. Turning it off keeps earlier conversations. |
| `chats` | Read or resume a saved conversation. A resumed chat uses the current model and latest finding and saves as a new thread when enabled. |
| `queue folder` | Parse a directory of existing exports while you use the menu. Use `jobs` to approve the import. |
| `process` | Queue a summary of the HTTP status codes and available body lengths in saved evidence. |
| `jobs` | Collect the current job. One job runs at a time. Collect it before switching workspaces or quitting. |
| `ollama` | List installed models from the local Ollama service at 127.0.0.1 on port 11434 and choose one. Start Ollama first. |
| `cvss` | Calculate the base score and rating from a supplied CVSS 3.1 vector. Copy the result into your draft if appropriate. |
| `export 1` | Choose a new filename ending in .pdf, .md, .html or .json. PDF uses standard Latin fonts. |

### Encrypted workspace copies

Run `vault` and choose a new directory. Enter a passphrase of at least 12 characters twice. ScopeDesk opens the encrypted copy after checking its integrity. Reopen that same folder using the Workspace menu or `--workspace`. Keep the passphrase somewhere you can recover it.

Vaults require Python 3.11+ with SQLite serialization and the full install. SQLite runs in memory. Each saved change rewrites the encrypted snapshot using AES-GCM with a fresh nonce and a scrypt-derived key. Open one instance per vault. Large databases need extra memory and write time. Original workspaces, imported source files and exported reports remain separate, with their original protection. Back up the vault after closing ScopeDesk.

## Give a draft some context

Suppose you're writing up an observation from a test account. You have a short note about what the role can do and a copy of the API documentation. Save both once, then choose which ones to use each time you ask a question.

1. Type `add doc`. For a first try, choose `openapi`, enter `examples/reference.json`, and accept the preview. ScopeDesk gives it an ID such as D1.
2. Type `docs` to search by title, type or content. Use the number alone, such as `1`, when a prompt asks for a document number.
3. Choose **AI provider** in the main menu. Type `ask What does the documentation say this service does?`. Leave the finding blank and select document 1. Check the outgoing text before typing YES. Ask a follow-up or press Enter to leave.
4. With a saved finding, use `draft 1` to propose a new executive summary. Select a reference or use attached evidence. Check the wording and citations. Saving the replacement resets the finding to Hypothesis and clears its prior approval.

Use `summarize my workspace` and `show incomplete findings` without an API key. The first displays counts. The second lists gaps and review flags. Free-form questions use `ask` or `chat` and a configured model.

### What gets stored and sent

- **policy**, **workflow**, **roles** and **reference** store the text you approve in the workspace database. Use sanitized UTF-8 text or Markdown up to 40,000 characters. Documents are searchable and deduplicated by type and content.
- **openapi** accepts local OpenAPI 3.x or Swagger 2.0 JSON up to 2 MB. It keeps the title, specification version, method counts and up to 100 short operation summaries. It skips URLs, examples and schemas as separate fields and never follows references. Check the summary text itself for sensitive details.
- Questions include workspace status counts, up to eight selected documents, your optional finding and the last three exchanges in that chat. The 48 KB limit applies to the encoded packet. Private notes stay local. Chat history is temporary unless you enable local saving. Saved documents persist.
- Drafts must cite an attached evidence ID such as `[E1]` when evidence is available, or a selected reference such as `[D1]` otherwise. ScopeDesk checks IDs. You still need to confirm that each source supports the wording.

## A quick tour

Type `practice` at the main menu or run `py -3 -m scopedesk --practice` from PowerShell. On Linux use `python3 -m scopedesk --practice`. It takes a synthetic report through the importer and draft checks in a temporary workspace. Look for one group, one excluded entry and two review flags. The exercise cleans up after itself.

You can use menu numbers or short phrases. Type `help` for the supported commands. Replace 1 with a finding ID from your workspace.

| Command | What happens |
| --- | --- |
| `import folder` | Preview a directory of existing reports and approve them together |
| `show findings` | List the drafts and their current decisions |
| `show finding 1` | Read a draft with its attached evidence |
| `check 1` | See missing fields, matching descriptions, similar titles and shared evidence |
| `notes for 1` | Read private notes or add one |
| `ai review 1` | Reuse a saved review or approve a new request |
| `validate 1` | Record a human review decision |
| `export 1` | Check the preview and approve a new Markdown, HTML, PDF or JSON file |

The command parser accepts a fixed set of phrases. Checks run locally and leave your review decision alone. Similar titles can describe different issues. A missing field means the draft needs attention, even when the underlying observation is correct.

Folder import reads XML and JSON files directly in the chosen directory. It skips symlinks, malformed files and identical copies. There is a limit of 100 eligible files and 64 MiB per folder, plus the per-file setting. Review the filenames and counts before you confirm. ScopeDesk writes the accepted summaries in one transaction, so a failed save can be retried without duplicating records.

## Try it with one request

From the source folder, run `py -3 examples/lab.py first-run` on Windows or `python3 examples/lab.py first-run` on Linux. This starts a local server, reads its status once, and saves the response alongside a scope file and a role rule. Choose a fresh folder name if you've run it before.

Open ScopeDesk from the same folder.

1. **Program and scope** — open `first-run/scope.json` in a fresh workspace. Read the scope before you confirm it. Scope stays fixed for that workspace.
2. **Test accounts and sessions** — add an account called `demo` with the role `observer`.
3. **Import assessment evidence** — enter the session ID, then `first-run/record.har`. The first entry is `0`.
4. **Report editor** — create a draft called “Check the status response”. Press Enter to skip unknown fields. Link the evidence ID from the import.
5. **Compare documented role rules** — select that draft and open `first-run/rules.json`. You should see `Matches`. The server returned 200 and the observer rule allows 200.

A status code only tells part of the story. A login page can return 200 too. Check the original response before drawing a conclusion.

## Already have a report?

You can type these commands at the main menu. Existing workspaces pick up the new tables when you open them.

- `import` reads a Burp **issues XML** export or a ZAP **traditional JSON** report. It checks the exact URL list in your workspace, shows a sample and asks before saving. The default file limit is 8 MB. You can raise it to 32 MB in Settings.
- `inbox` searches by title, URL, source or rule ID. Enter a group ID to preview a draft. Each draft starts as a hypothesis. Attach supporting evidence in the report editor.
- `notes` shows private notes and other findings linked to the same evidence. Notes stay in the local SQLite file and are left out of reports and AI prompts.

Two entries share a group when their source, rule ID, title, URL and reported severity match. This keeps repeated observations together even when you import a later report. Identical files count once. Different parameters or methods can appear in the same group, so check the original before deciding whether two observations describe the same issue.

The importer reads local files only. It retains the summary fields above, counts and a file hash. Titles and URL paths can contain sensitive information. Review the source file before importing it. For this summary view, scope checks cover URLs only. Method restrictions are checked separately when you attach a HAR entry.

## Working with real captures

Use a separate browser profile for each approved test account. List the exact URLs and methods in [scope.json](examples/scope.json). Exclusions win. URLs with queries or fragments are rejected.

ScopeDesk saves the method, URL, status, account alias, role, file hash and entry index. Where the capture includes a response body, it also records its length and a fingerprint you can compare within the workspace. Keep the original HAR private. Default workspaces and exported reports are plain files, so check URLs and notes for sensitive details before sharing.

**Validation queue** records your decision. Editing a reviewed draft resets it to Hypothesis. **Export report** writes Markdown, HTML or JSON to a new file.

## Optional AI review

Choose **AI provider**, enter a model ID, and set the matching environment variable from [.env.example](.env.example) in the shell that starts ScopeDesk. For a local model, choose **Local** and enter the port of your OpenAI-compatible server. **AI review** shows you the exact draft before you decide whether to send it. Model notes never change a finding's status. You can save a reply locally after reading it. When the same draft and provider settings come up again, ScopeDesk displays the saved reply first. Press Enter to reuse it without another API call.

## If Python can't find scopedesk

Open the folder that contains both `pyproject.toml` and `scopedesk/__main__.py`. A ZIP needs to be extracted first. If the package folder is missing, download a complete copy. To launch from any directory on Windows, run these commands once from the source folder.

```powershell
py -3 -m pip install --user .
Set-Location $HOME
py -3 -m scopedesk --workspace "$HOME\research\program-one"
```

For an isolated install, run `.\install.ps1` or `sh install.sh`. Each installer prints the path to its own Python interpreter.

## Development

Run `python -m unittest discover -s tests -v` from the project root. [Test notes](TESTED.md) explain what the benchmark measures. To add a review plugin, register a trusted Python callable under `scopedesk.review`. It receives a report dictionary and returns a JSON-compatible result.

[MIT license](LICENSE)
