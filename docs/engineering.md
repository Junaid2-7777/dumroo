# Engineering notes and AI record

## A question a reviewer can change

Start with the study question. Change **Lab timing** to **At least 30 days after start** and enter **90** under **Within**. This asks for an observation on days 30 through 90, inclusive. Restore the study to remove both bounds. The release history remains intact. A withheld response is a valid outcome. The interface never suggests a neighboring threshold to try on the same people.

The timed change rehearsal started from a version that had only an upper limit. It added the lower bound to model validation, the displayed definition, bound SQL and the browser. [The boundary test](../tests/test_interval.py) uses days 29, 30, 90 and 91. After the first release, narrowing a permitted window can be refused. The exercise is reproducible on the supplied templates. It is a local engineering test, not a measured finalist performance.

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

The [launcher](../secondquery/__main__.py) reserves the loopback port and obtains an exclusive operator lease before refreshing a workspace. It invalidates existing reports during the refresh and shows progress on an interactive terminal. The [operator report](../secondquery/audit.py) renders the audit as a local file. A second launcher cannot replace an active study. Stop the server before importing again.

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

The alternatives concerning total-only comparisons, age and pairwise checks were rejected in design. The history experiment later confirmed the pairwise failure in the running system. The dependency and CSV issues occurred during implementation. The plans and tests distinguish design counterexamples from observed failures.

## Deliberate limits

There is no arbitrary SQL, public upload, external inference service, person-level result or row export. These paths would let users evade the intended review boundary. The local study does not implement a production multi-tenant identity system. Its private key and stores require local file protections. It cannot prevent an operator from creating a new history.

The vocabulary covers the supplied products and numeric tests with a conservative fallback. Unrecognized terms can conceal an exposure. Reviewed conversions are explicit and unknown units stay quarantined. The reference and production paths share a written clinical definition, so agreement cannot exclude every shared mistake. The independent reference certifies the specified study only. Other questions have regression tests. The database memory setting is a buffer limit and does not cap all process memory.
