# Engineering notes and AI record

## A question a reviewer can change

Remove the drug and lab filters to ask about diabetes alone. The [benchmark](benchmarks.md) independently checks the members of this second question and runs it against the same history as the study. An edited question does not inherit the preset's independent verification. The [review walkthrough](judge.md) also includes a timed plan for trying a new follow-up and adding a 14-day shortcut.

The earlier implementation rehearsal started with an upper limit only. Adding the first eligible day required four changes.

1. In [`Question`](../secondquery/query.py), validate `min_days` from 1 to 36,500. Require a drug, a lab and an after-start relationship. Reject an upper bound earlier than the lower bound.
2. In `Question.definition`, print both inclusive bounds when present. The first allowed day defaults to the next calendar day.
3. In `members`, bind the lower and upper limits against the difference between the measurement day and the first start. Select the first exposure before filtering on age.
4. In [the workbench](../secondquery/static/app.js), show the active window, clear dependent fields when their anchors disappear and hide stale results after an edit.

[The interval test](../tests/test_interval.py) places observations on days 29, 30, 90 and 91. The 30–90 window includes both boundary days. The same history then refuses a narrower query. The [earlier 18-test run](../reports/rehearsal.json) records automated checks during development. Its duration measures test execution only. The [release suite](../reports/tests.json) reruns the interval case. No live finalist performance has been measured.

## Trace the path

| Step | Responsibility | Read |
| --- | --- | --- |
| 1 | Check the input files before and after processing. Stage a new store privately and publish after validation. | [study.py](../secondquery/study.py) |
| 2 | Check CSV boundaries, link events, deduplicate and reconcile every logical record. | [ingest.py](../secondquery/ingest.py) · [normalize.py](../secondquery/normalize.py) |
| 3 | Compare the earliest metformin dates and exact cohort against a separate raw CSV algorithm. | [reference.py](../secondquery/reference.py) |
| 4 | Parse supported criteria and form a private set of patient references. | [query.py](../secondquery/query.py) |
| 5 | Check and commit the release against the partition of all previous answers. | [ledger.py](../secondquery/ledger.py) |
| 6 | Return the decision over loopback. The isolated lab constructs fresh test records from the four file templates. | [api.py](../secondquery/api.py) · [fixtures.py](../secondquery/fixtures.py) |

DuckDB holds the clinical tables and private row dispositions. A small SQLite file stores the study history because it needs a durable writer transaction across clients. Only the browser and count contract are intended for researchers. Clinical queries use a fixed set of SQL operators and bound parameters. The researcher cannot select a database or upload a file. The study keeps one history across browsers and restarts. Both demonstrations have their own temporary workspaces.

The [launcher](../secondquery/__main__.py) reserves the loopback port and obtains an exclusive operator lease before refreshing a workspace. It invalidates known reports during the refresh and shows progress on an interactive terminal. The [operator report](../secondquery/audit.py) renders the audit as a local file. A second launcher cannot replace an active study. Stop the server before importing again.

The [privacy lab](../secondquery/study.py) injects three faulty observations into a disposable copy of the controlled example. It checks the exact reason for each rejected ordinal and rechecks the original cohort. For the fourth fault it adds an identifying field to an otherwise valid question and requires a specific validation failure. [Negative controls](../tests/test_judge_operator.py) swap two expected row reasons and try a permissive question model. Both must prevent verification.

For the [History test](../secondquery/history_test.py), two criteria divide 80 derived records into four equal groups. The third criterion divides the groups unevenly. Each comparison with just one earlier answer clears the floor. Checking both earlier answers together reveals the small pieces. The test exercises the same importer, query functions and release ledger as the study.

## Where automation helped and where it failed

OpenAI Codex assisted with research, design, implementation, vocabulary review, fixtures, testing, documentation and packaging. Sound produced the synthetic narration. The video uses captures of the local UI, caption overlays and a reconciliation table from the benchmark. There is no model call in the application.

| Early approach | What exposed the problem | Change |
| --- | --- | --- |
| Trust the database CSV reader in strict mode. | An unterminated quote and a blank record could disappear from the logical record count. | Check boundaries separately with Python CSV and reject disagreement. |
| Compare only totals. | The eligibility tests can swap two people without changing the number. | Check the exact set and first dates. Keep the raw reference in memory. |
| Compute age from displaced birth and start dates. | A leap year changes the calendar anniversary even when elapsed days stay fixed. | Compute calendar age before shifting. Persist the age at each start. |
| Rely on the global Python installation. | A clean environment lacked NumPy. A second run repeatedly attempted to import pandas for scalar database functions. | Pin both, validate an isolated runtime, record the failed attempts and remeasure. |
| Check each previous query separately. | A third question can divide joint groups too finely even though each pair looks acceptable. | Maintain the complete partition, including nonmatches. |

The alternatives concerning total-only comparisons, age and pairwise checks were rejected in design. The history experiment later confirmed the pairwise failure in the running system. The dependency and CSV issues occurred during implementation.

The review also found two places where convincing checks could pass for the wrong reason. A bracketed folder name could match a sibling directory in the database reader. The [literal-path regression](../tests/test_judge_ingest.py) uses two folders with equal totals and the same study answer but different diagnosis-only results. The importer now escapes path patterns. In the privacy lab, the original request containing only a forbidden field could fail simply because it had no valid criteria. Adding that field to a valid question isolates the identifier check.

## Deliberate limits

There is no arbitrary SQL, public upload, external inference service, person-level result or row export. These paths would let users evade the intended review boundary. The local study does not implement a production multi-tenant identity system. Its private key and stores require local file protections. It cannot prevent an operator from creating a new history.

The vocabulary covers the supplied products and numeric tests with a conservative fallback. An unrecognized product that could displace a known first exposure blocks affected drug questions. An unfamiliar label can still conceal an exposure when there is no recognized record for that drug. Reviewed conversions are explicit and incompatible units stay quarantined. See the [mapping limits](ingest.md).

The reference and production paths share a written clinical definition, so agreement cannot exclude every shared mistake. The startup comparison covers the specified study. The benchmark separately checks diagnosis alone. Other questions rely on validation and regression tests. The database memory setting limits its buffer pool and does not cap all process memory.
