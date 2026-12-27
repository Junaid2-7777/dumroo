# Results on the supplied synthetic folder

**66 distinct patients qualified.** A separate calculation read the four CSVs directly. It agreed on exactly who qualified and on the earliest metformin day for every accepted exposure history, including starts before age 18. The result answers the challenge definition. It makes no clinical or causal claim.

## Where the 1,891,032 input rows went

| File | Input | Retained | Exact repeats removed | Rejected | Stored facts |
| --- | ---: | ---: | ---: | ---: | ---: |
| Patients | 3,539 | 3,539 | 0 | 0 | 3,539 |
| Conditions | 35,874 | 35,874 | 0 | 0 | 35,874 |
| Medications | 371,210 | 371,210 | 0 | 0 | 423,290 |
| Observations | 1,480,409 | 1,464,490 | 1,249 | 14,670 | 1,464,490 |
| **Total** | **1,891,032** | **1,875,113** | **1,249** | **14,670** | **1,927,193** |

The [benchmark](../reports/benchmark.json) recounts decisions and stored facts. The operator report on the same input explains the differences. These are source-row statistics. A single patient can contribute many rows, and several checks can apply to one row.

- **Optional fields.** The importer kept 2,000 patient rows with no death date and 22,007 diagnoses with no stop. It found 11,819 blank medication stops and cleared 70 unusable stops while preserving the valid starts.
- **Ingredients.** All 371,210 prescriptions matched reviewed products. The 51,277 combination prescriptions produced multiple ingredient facts. An ingredient can appear in several prescriptions for the same person.
- **Observations.** All 14,670 rejections failed the unit policy. The importer converted 10 globulin results from g/dL to g/L. All 51,831 blank units belonged to categorical observations. The 69,531 blank encounters did not by themselves invalidate a result.
- **Chronology.** The operator report flagged 141 prescription starts and 2,081 observations after recorded death. The question specifies no death cutoff. These flags invite review while the study uses the stated event criteria.

For a new folder, inspect the private `audit.html` or `audit.json` for every rule, including zero hits. The [ingestion guide](ingest.md) explains the denominators and how retained, removed and rejected rows reconcile.

## Does moving the files or shifting dates change the answer?

| Preparation | Seconds | Same members and first dates as CSV calculation | Same history file |
| --- | ---: | --- | --- |
| Fresh workspace with date shifts | 23.09 | Yes | Baseline |
| Same files under a path with spaces | 20.22 | Yes | Yes |
| Date shifting disabled | 19.96 | Yes | Yes |

The full comparison matched **1,927,193 facts** between shifted and unshifted stores. Every persisted date moved by its patient's fixed offset, including birth, death, starts, stops and measurements. Missing dates stayed missing. Ages at drug start stayed the same. This check includes people outside the qualifying cohort.

The final [measured attempt](../reports/benchmark.json) took **67.98 seconds** for three imports and the additional checks. Windows 11 ran Python 3.14.7 on an AMD Ryzen 9 5900HX with four DuckDB threads. Peak process memory was 1.61 GiB. The first database occupied 52,703,232 bytes. Installation time is excluded. Filesystem caches could have been warm.

| Question after import | Decision | Median | 95th percentile |
| --- | --- | ---: | ---: |
| Study preset | Released | 24.54 ms | 27.39 ms |
| Diabetes diagnosis alone | Released | 11.11 ms | 12.03 ms |

Each row summarizes 50 timed in-process HTTP requests after five warmups. These timings include database work and the release decision. They exclude network transit and browser rendering. See [benchmark methods](benchmarks.md).

## What the checks establish

- [147 Python tests](../reports/tests.json) passed without skips. They include replacement data, shuffled rows, equal totals with different members, malformed fields, concurrent requests and damaged history.
- [Chrome](../reports/browser.json) and [Edge](../reports/browser-edge.json) each passed 80 checks covering desktop and emulated mobile layouts. The preset and isolated demonstrations used the running local service. Editor, retry and malformed-response checks used intercepted responses.
- The [privacy lab](../reports/demo.json) rejected four faulty inputs and released 20, withheld the next answer, then released 10. In the [history test](../reports/history-test.json), the first two counts were 40 each. The third passed both separate comparisons and failed the combined check.
- In two orders of five controlled questions, a simple floor allowed all five. The full history allowed four in one order and three in the other. This illustrates a cost of stricter protection on constructed examples. It does not estimate refusal rates for other workloads.

The [earlier interval exercise](../reports/interval-ui.json) and [operator layout check](../reports/audit-ui.json) are historical development evidence. They are excluded from the browser totals above.
