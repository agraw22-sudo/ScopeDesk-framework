# Verification notes for 0.9

Linux, Python 3.12.16, 97 tests collected. 92 passed locally and five were skipped because Textual and CVSS were unavailable. Version, practice and diagnostics ran. See [Actions](https://github.com/agraw22-sudo/ScopeDesk-framework/actions) for the full dependency matrix and Windows portable checks.

Tests use synthetic summaries, a temporary Git repository, mock GitHub and SMTP responses, local policy files and disposable databases. They cover signature changes, permission denial, rollback, revocation, protected replies, stale feedback, migration, altered events, reminders and file imports. Real delivery, external policy changes, GitHub writes from the app, manual Windows desktop use and hostile PDF containment have not been verified. The signed checklist mechanism accepts data only.

# Verification notes for 0.8

The full Linux Python 3.12 suite passed 76 tests locally. New coverage includes concurrent editing, preserving stale drafts, backup corruption, vault passphrases, job restart, metadata comparisons and keyboard navigation through the Textual editor. Version checks and Windows Credential Manager calls use simulated responses. The tests use synthetic data and disposable folders.

GitHub Actions runs the suite on Windows and Ubuntu with Python 3.10 and 3.12. Python 3.10 skips both vault tests. The portable build checks the executable, imports the UI and Windows adapter, and runs practice and diagnostics. See [Actions](https://github.com/agraw22-sudo/ScopeDesk-framework/actions) for results. Manual rendering, desktop installation and saving a key to a real Windows account need separate checks.

# Verification notes for 0.7

The full Linux Python 3.12 suite passed 65 tests. Ten new tests cover persistence and private memory exclusion, current policy selection, semantic ranking with deterministic vectors, index refresh and failure recovery, the loopback embedding request, incorrect quotes, declined requests, malformed model output, token counts, pricing and reviewer calibration.

These tests use simulated AI and embedding services. They check the software contracts and handling of incomplete evidence. They do not measure real model quality or guarantee that a cited passage supports a claim. Windows CI builds the portable ZIP and runs version, practice and dependency checks. See [Actions](https://github.com/agraw22-sudo/ScopeDesk-framework/actions) for each commit's result.

# Verification notes for 0.6

The local Linux Python 3.12 environment passed all 55 tests after the v0.6 changes. GitHub Actions also passed the suite on Linux with Python 3.10 and 3.12 and Windows with Python 3.10 and 3.12. Python 3.10 skips the vault test because SQLite serialization requires a newer Python. The suite covers the earlier importer, scope, validation, vault and reporting behavior plus the additions below.

- Textual headless navigation, finding search, literal markup in titles and returning to a console action.
- Evidence filters, malformed numeric filters and SQL injection attempts in search terms.
- Local search across documents, findings and private notes.
- Policy change detection, declined revisions, retained history and unchanged authorization settings.
- AI fallback after a temporary provider failure, provider provenance, authentication failures and a route with no alternate destination.
- Queue limits, cancellation before execution, worker failures and collecting multiple jobs.
- Public documentation URL checks, Firecrawl request format and GitHub ownership checks.
- Diagnostics that omit API key values.

The integration suite starts a loopback server and imports its captured HTTP exchange. No third-party assessment is involved. AI, Firecrawl, GitHub and Ollama tests use simulated responses. Real service credentials, availability and model output quality remain unverified.

The Windows package builder produces a ZIP with an unsigned distlib PE launcher, the Python 3.12.10 embeddable runtime and Windows x64 dependency wheels. The archive and launcher payload were inspected on Linux. GitHub Actions built the Windows package and successfully ran its native executable with --version, --practice and --doctor. The Windows test suite also exercised the interface headlessly. The desktop shortcut installer and manual rendering in Windows Terminal remain unverified. Results and the tested Windows download are available in [the verification run](https://github.com/agraw22-sudo/ScopeDesk-framework/actions/runs/49004402899).

Run from the repository root with the full extras installed.

```sh
python -m unittest discover -s tests -v
python benchmark.py
```

The benchmark repeats six fixed status-rule examples 1,000 times. It reports timing, peak traced Python allocations, status-rule accuracy and a status-rule false-positive rate. Those results only describe the fixed comparator examples. They do not measure vulnerability discovery accuracy.

Background tasks are limited to eight uncollected jobs. They are kept in memory and are lost when the process closes. They do not resume after a crash. The worker setting takes effect when opening a workspace.

Policy monitoring checks on workspace startup when enabled. Remote checks require confirmation. There is no scheduler while the program is closed. Search uses indexed metadata filters and substring matching. An online plugin store and repository editing from the application are still pending.
