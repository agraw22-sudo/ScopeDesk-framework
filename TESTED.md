# What the tests cover

Run these from the checkout with Python 3.10 or newer.

```sh
python -m unittest discover -s tests -v
python benchmark.py
```

The tests start a server on the loopback interface, save one HTTP exchange, and check what survives an import and export. They also cover scope rules, duplicate entries, review decisions, stale edits and database rollback.

The AI tests use simulated replies. They check request formats, redirects and retries. Live model quality and provider credentials need a separate check.

The benchmark repeats six examples 1,000 times. It measures how quickly the comparator can match HTTP codes to a role rule and how much Python memory it allocates. Its accuracy score applies only to those six examples. A rule match alone can't tell you whether someone saw data they shouldn't have seen.

## Version 0.5 checks

Install the full extras before running the suite to exercise the PDF, CVSS and encrypted workspace tests. The vault tests include wrong passphrases, concurrent access, closing and reopening, and a simulated failure during file replacement. The Ollama and model tests use simulated responses. Verify any generated wording against the original records.
