# Results on the supplied synthetic folder

**66 distinct qualifying patients.** Both calculations agreed on the exact set and all first exposure dates. The challenge definition does not establish a clinical diagnosis, recommendation or causal effect.

## Can the result survive a different run?

| Preparation | Seconds | Same people | Same first dates as raw reference | Same persisted history |
| --- | ---: | --- | --- | --- |
| Fresh state, shifted dates | 25.86 | Yes | Yes | Baseline |
| Same files under a path with spaces | 21.90 | Yes | Yes | Yes |
| Date shifting disabled | 23.27 | Yes | Yes | Yes |

The [recorded run](../reports/benchmark.json) took 74.47 seconds in total on Windows 11 with Python 3.14.7, an AMD Ryzen 9 5900HX, 16 GB of RAM and four DuckDB threads. The process peaked at 1.57 GiB across all three imports and the extra tests. The first clinical database occupied 52,703,232 bytes. The measurement excludes installation. Filesystem caches could have been warm.

A warmed, serial, in-process HTTP test made 50 timed requests per predicate after five warmups each. Official question p50 and p95 were 27.30 and 30.20 ms. Diagnosis-only p50 and p95 were 7.83 and 9.04 ms. The test measured repeated decisions, including JSON handling and database work. Network round trips, initial import and browser rendering are outside this metric. See [methods and caveats](benchmarks.md).

## Attempts to break the workflow

- [71 Python tests](../reports/tests.json) passed without skips, including a full-source reference comparison. Two installed framework dependencies produced deprecation warnings. The test client uses its pinned HTTPX version.
- [28 desktop and phone checks](../reports/browser.json) covered the live preset and the isolated lab in Chrome. [21 further checks](../reports/interval-ui.json) exercised time windows, upper-bound errors, restoring the preset and withholding in isolated sessions.
- [Four faulty inputs](../reports/demo.json) triggered the intended decisions. The guarded demonstration produced a released answer, a uniform refusal and another permitted release.
- Two orders of the same five questions produced four and three permitted answers respectively, against five for a plain threshold. This is a constructed example of lost utility. It does not estimate refusal rates for other workflows.
- The source replacement test changes the people, source order, cohort membership and file sizes. The result changes. A separate test swaps members while preserving the total to challenge the independent check.

An early clean run failed to register a Python database function without NumPy. A later run suffered severe callback overhead without pandas and was interrupted. The locked runtime includes both. The first native timing run coincided with code edits, so the table uses only the final pinned, unchanged-code run.
