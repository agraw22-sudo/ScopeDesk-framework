# ScopeDesk 0.1 verification record

Linux, CPython 3.12.16. All 12 unittest cases passed. A separate terminal exercise created a loopback fixture, imported its authorization and first HAR entry, associated the observer role, drafted a finding, compared the rule, recorded a false-positive decision and exported Markdown. A wheel built with setuptools was installed into a fresh virtual environment and launched from outside the source tree.

| Benchmark measurement | Observed in one run |
| --- | ---: |
| Distinct labeled status-rule cases | 6 |
| Comparisons, one worker | 6,000 |
| Elapsed time | 0.030192 seconds |
| Peak traced allocation during comparison | 1,593,686 bytes |
| Correct status-rule decisions | 6,000 of 6,000 |
| False discrepancies | 0 of 3,000 matching observations |

The only measured accuracy is agreement between a deterministic status comparator and six fixture labels. Discovery precision, recall, human validation accuracy, model accuracy, full-process memory and cloud latency are unmeasured. Windows and WSL runs, live provider authentication, provider-specific model compatibility and platform submission were not tested. The local advisor test used a protocol fixture without a language model.

To reproduce, run the test suite and benchmark commands in README.md. Runtime and memory measurements vary with host and interpreter.
