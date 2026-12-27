# Results on the supplied synthetic folder

**66 distinct qualifying patients.** Both calculations agreed on the exact set and all first exposure dates. The challenge definition does not establish a clinical diagnosis, recommendation or causal effect.

## Can the result survive a different run?

| Preparation | Seconds | Same people | Same first dates as raw reference | Same persisted history |
| --- | ---: | --- | --- | --- |
| Fresh state, shifted dates | 28.36 | Yes | Yes | Baseline |
| Same files under a path with spaces | 22.65 | Yes | Yes | Yes |
| Date shifting disabled | 23.11 | Yes | Yes | Yes |

The [recorded run](../reports/benchmark.json) took 77.94 seconds in total on Windows 11 with Python 3.14.7, an AMD Ryzen 9 5900HX, 16 GB of RAM and four DuckDB threads. The process peaked at 1.57 GiB across all three imports and the extra tests. The first clinical database occupied 54,276,096 bytes. The measurement excludes installation. Filesystem caches could have been warm.

A warmed, serial, in-process HTTP test made 50 timed requests per predicate after five warmups each. Official question p50 and p95 were 33.24 and 37.46 ms. Diagnosis-only p50 and p95 were 10.43 and 14.36 ms. The test measured repeated decisions, including JSON handling and database work. Network round trips, initial import and browser rendering are outside this metric. The previous pinned build measured 27.30 and 30.20 ms on the official question. The current build verifies every partition and the full overlap index on each request. Machine load also varied, so this comparison cannot isolate the cost of the new checks. See [methods and caveats](benchmarks.md).

## Attempts to break the workflow

- [102 Python tests](../reports/tests.json) passed without skips, including a full-source reference comparison. Two installed framework dependencies produced deprecation warnings. The test client uses its pinned HTTPX version.
- [46 desktop and emulated phone checks](../reports/browser.json) covered the live preset, lab search and both privacy examples in Chrome. [An earlier set of 21 checks](../reports/interval-ui.json) exercised time windows, upper-bound errors, restoring the preset and withholding in isolated sessions.
- [Four faulty inputs](../reports/demo.json) triggered the intended decisions. The guarded demonstration produced a released answer, a uniform refusal and another permitted release.
- In the [third-question example](../reports/history-test.json), the first two counts were 40 each. Both pairwise checks passed. The full history withheld the third answer. The study history was separate.
- The private [operator report](../reports/audit-ui.json) opened and expanded all four sections at widths of 320, 390 and 1,440 pixels with no external requests.
- Two orders of the same five questions produced four and three permitted answers respectively, against five for a plain threshold. This is a constructed example of lost utility. It does not estimate refusal rates for other workflows.
- The source replacement test changes the people, source order, cohort membership and file sizes. The result changes. A separate test swaps members while preserving the total to challenge the independent check.

An early clean run failed to register a Python database function without NumPy. A later run suffered severe callback overhead without pandas and was interrupted. The locked runtime includes both. The first native timing run coincided with code edits, so the table uses only the final pinned, unchanged-code run.
