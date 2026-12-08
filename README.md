# ScopeDesk 0.1

ScopeDesk is a Python terminal workbench for reviewing authorized web and API traffic you already collected. It stores a separate SQLite database per research workspace. The analyst can compare documented role permissions with HTTP outcomes, ask a model to critique evidence, record a verification decision and export a reviewed report.

## Run

Extract the archive, open a terminal in the directory containing this README, and use Python 3.10 or later with SQLite JSON support. The application uses only the Python standard library.

Windows PowerShell:

    py -3 -m scopedesk --workspace .\research\program-one

Linux or WSL:

    python3 -m scopedesk --workspace ./research/program-one

The source runs directly with no install or API key. For a virtual environment with a console entry point, run `sh install.sh` or `.\install.ps1`, then launch `.venv/bin/scopedesk` or `.\.venv\Scripts\scopedesk.exe`. Packaging can require access to the Python package index for setuptools. Select a numbered action and press Enter. Type q at the main menu to quit. Workspace changes commit immediately.

## First run with a real local capture

1. Run `python examples/lab.py first-run` using your Python 3 executable. It starts a temporary loopback server, reads its status once, and creates a capture, scope and role rule in a new directory. Each run needs a fresh directory.
2. Start ScopeDesk with a fresh workspace. Select **Program and scope**, import `first-run/scope.json` and review the authorization.
3. In **Test accounts and sessions**, create the alias `fixture-a` and role `observer`. Use the returned ID in **Import assessment evidence**, choose `first-run/record.har`, and select entry 0.
4. Open **Report editor**, start a finding titled “Check documented status behavior,” and link the evidence ID. Leave unknown fields empty. In **Compare documented role rules**, use the finding ID and `first-run/rules.json`. The result should be Matches, with expected and observed status 200.
5. In **Validation queue**, inspect the evidence and select False positive if your hypothesis was that the route returned an unexpected status. In **Export report**, choose a new .md, .json or .html file. Existing files are protected against overwrite.

## Program onboarding and separation

Record the current program name, authorization reference, restrictions, permitted methods and exact permitted URLs in a local scope JSON file. Start from examples/scope.json. The same manual process supports HackerOne, Bugcrowd, Intigriti, YesWeHack and private engagements. Researchers interpret program rules and text restrictions themselves. The app enforces exact URLs and methods and applies exact exclusions first. A broad domain or wildcard is insufficient. Queries, fragments, embedded credentials, ambiguous paths and percent-encoded paths are refused. Use public route names or approved synthetic identifiers only. Scope is fixed after import. Create a separate workspace for a changed policy.

Create authorized test accounts through the program's prescribed signup process. Use a separate browser profile per account, synthetic records and an alias per profile. Authenticate in the browser. Capture only your own permitted activity. Keep raw HARs private, outside the project and outside synced folders unless approved. During import, associate the selected entry with the correct alias and role. This association is a researcher attestation. The framework does not use cookies or passwords, replay sessions, send requests to assessment targets, or execute active tests. Program rate limits and disruptive-action approvals for live target traffic therefore have no runtime implementation.

Imports store the permitted URL, method, response status, source file SHA-256, zero-based entry index, session ID, and response content length and keyed fingerprint when HAR content is available. Text is encoded as UTF-8 and base64 is decoded before hashing. These are fingerprints of HAR content, not necessarily original wire bytes. The fingerprint supports equality comparisons within one workspace. Request and response headers, query values, cookies and bodies are excluded. Preserve originals separately for reproduction. SQLite uses foreign keys and transactions; records are local and editable by the workspace owner. Hashes help correlate originals and do not authenticate capture provenance. The database and exports are unencrypted. Keep them under a private OS account or encrypted volume. Manual report notes and URLs need researcher review for personal data.

## Analysis and validation

Use separate session IDs for each role. Link multiple observations to one draft and use **Comparison and plugins** → status to group records by method and URL. The rules comparator accepts arrays in examples/rules.json and returns Matches, Discrepancy or Unmapped by evidence ID. It evaluates HTTP status only. A 200 can contain a denial page and two 200 responses can represent different privileges. Compare fingerprints and inspect the approved originals. Record the documented rule, sanitized relevant excerpts, independent repeat observation, expected/observed behavior, prerequisites, demonstrated impact, alternative explanations and limitations in the editor. For multiline material, condense the steps into a numbered line. Reviewers assign severity/CWE manually and must explain CVSS or record why it is unscored.

Findings start as Hypothesis. Choose Candidate for evidence deserving review, Inconclusive when evidence is insufficient, or False positive when the hypothesis is contradicted. Verified requires linked evidence, every report field, a distinct expected and observed result, a named reviewer and explicit attestation of authorization, reproduction and demonstrated impact. The program checks completeness; the reviewer checks truth. Editing resets the decision to Hypothesis. A concurrent change invalidates an open review or editor. Reports show decision and reviewer alongside the evidence. All three exports are local drafts for manual platform entry. No platform submission or credentials are required.

## AI providers

Select **AI provider**, then choose a provider and model ID enabled on your account. Set its key in the parent shell using your usual secret manager. Names are listed in .env.example. Keys are read from process environment; they are never requested in report fields, written into the database or included in logs. The app does not load dotenv files. Local models use an OpenAI-compatible chat completion endpoint on 127.0.0.1 and a configurable port. A local key is optional. Anthropic uses Messages; Gemini, OpenRouter and OpenAI use chat completions. Model-level parameter support varies.

**AI review** previews the exact finding packet and destination before transmission. The model receives researcher notes and projected evidence only. Retrieved text stays in a user message below fixed system instructions. Output is displayed as unverified text. There are no model tools, shell execution, automatic verification or automatic submission. Provider responses are size-limited; redirects are never followed. Settings control socket timeout, bounded retries for 429/503, maximum HAR size and local role-comparison workers. Timeout is per socket operation. Analysis of architecture, API documentation and workflows relies on researcher-supplied descriptions in the draft; there is no crawler or OpenAPI parser.

## Extension and operation

Third-party packages may publish a callable via a Python entry point:

    [project.entry-points."scopedesk.review"]
    my_review = "my_package.review:analyze"

The callable takes one report dictionary and returns a JSON-serializable result. Install only trusted packages in the same environment. Loading is explicit and plugins run with the process user's permissions. The built-in status plugin requires no extra packages. Activity log lists recent structured events, UTC timestamps and related object IDs. For a consistent whole-workspace backup, close the app before copying the workspace directory. Audit history excludes notes, HAR data, credentials and provider replies.

## Tests and evidence of coverage

    python -m unittest discover -s tests -v
    python benchmark.py

Linux CPython 3.12 was exercised using unit tests, mocked cloud provider contracts, a real loopback HTTP exchange, a local provider protocol fixture, SQLite persistence, transactional rollback and report export. The fixture checks protocol handling, not model quality. The benchmark repeats six labeled HTTP status outcomes over 6,000 comparisons and reports elapsed time, peak traced Python allocation, classification accuracy and false-positive rate. See TESTED.md for measured results. Windows and WSL launch commands are supplied; native execution on those platforms was not measured.

**Implemented and tested core:** scope checks, HAR projection, session labels, findings, verification gates, stale-review protection, offline comparison, rendering, provider packet construction and terminal launch. **Experimental:** model interpretation quality and third-party plugin compatibility. Cloud API calls require separately supplied keys and were tested with transport fixtures only. **Outside this release:** live authenticated requests, attack automation, automated vulnerability verification, direct platform integration, automated CVSS scoring, screenshot handling and broad false-positive or recall estimates. Researchers supply and verify substantive evidence.

## Source layout

- scopedesk/core.py and schema.sql — policy, capture projection, SQLite stores and validation
- scopedesk/__main__.py — menu and interactive review flows
- scopedesk/advisor.py — provider adapters and transport limits
- scopedesk/plugins.py and rules.py — offline extension and comparison interfaces
- scopedesk/output.py — Markdown, JSON and HTML export
- examples/ — scope, role rules and local fixture
- tests/ and benchmark.py — behavioral checks and reproducible measurements

