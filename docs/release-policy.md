# What changes after the first answer?

Suppose a researcher knows which person falls between two thresholds. Both resulting counts can clear a floor of 10. If their difference is one, subtraction can reveal whether that person also has the condition under study. [OpenSAFELY’s guidance on differencing](https://docs.opensafely.org/outputs/sdc/) motivated the additional check. The implementation here is a small study-specific experiment.

## One shared history

1. Start with one group containing every retained patient. A group represents identical membership in every count released so far.
2. Evaluate the requested criteria in private. Refuse an empty result or one smaller than 10.
3. For each existing group, split its members into matches and nonmatches. Withhold the answer if **any nonempty piece** would contain fewer than 10 people. This includes complements.
4. Otherwise replace the groups with their refined pieces. Commit the change before returning the count. A denial leaves the old partition intact.

After a release each nonempty group still has at least 10 members by construction. Any nonempty set obtained by intersecting, uniting or complementing released predicates within this population is a union of these groups. This argument concerns the released predicates only. It says nothing about inference from outside knowledge, a sequence of refusals or timing.

[The privacy tests](../tests/test_privacy.py) include a third question whose intersections with either preceding question appear safe. Their joint intersections fail. The randomized test independently rebuilds the membership vector for each person after every proposal and checks the decision against the partition algorithm.

The ledger stores each person once in a partition and once in an overlap index. Before each release decision it checks the signed partitions and index across all studies in the workspace. This takes time proportional to the total number of patients, even for a repeat. The release check then scans the active partition. The service serializes DuckDB access within one process. SQLite serializes writers across processes, starting before the history check and ending after the commit. The second of two simultaneous requests must respect the first committed decision. The history contains pseudonyms and is restricted to the operator.

## When a workspace changes

Changing the browser, order of fields, source folder name or date mode cannot clear history. Source bytes identify the snapshot. The overlap index prevents changed bytes from creating a second history for the same patient keys. A separate keyed check covers the complete ordered list of snapshot names and partition signatures. Removing a study together with its index entries, or restoring just one older signed partition, invalidates that check. The partition and its updated registry binding commit in the same transaction.

**Existing workspaces upgrade on open.** Stop older workbench processes first. A ledger with SQLite `user_version` zero must have the original valid key binding. The ledger verifies every surviving partition and reconciles every index entry before upgrading to version one in the same transaction. Failed upgrades roll back. Current workspaces never fall back to the older check when verification fails. Older binaries cannot reopen upgraded workspaces. The upgrade cannot reconstruct history already missing from the original format.

**A failed refresh does not authorize a count.** The importer stages a checked clinical store and replaces the destination file while the ledger holds its writer transaction. If replacement fails, SQLite rolls back the enrollment. If the replacement succeeds and the SQLite commit fails, a database file can remain on disk. No study handle or count is returned. After resolving a transient file or lock error, rerun the import with the original workspace and source files. Never use the presence of a database file as proof that the import succeeded.

**A running study remembers its last verified groups.** A new release can split one group into smaller groups. It can never join members of previously separate groups. Each open ledger checks this rule against its last observation of the study. It accepts further splits from other writers. It rejects an older or divergent copy that would undo a known split, even if the copy has the same number of groups. It updates its memory only after a successful transaction. [The API tests](../tests/test_judge_privacy.py) exercise these cases and check the minimum on freshly imported populations below, at and above ten.

**Preserve the original key and complete ledger.** If the study cannot verify its history, stop releases and have the operator reconcile the latest committed state. Memory cannot protect a release the process never observed or one lost before a restart. An authentic earlier copy of the entire database can still pass verification on reopening, as the [restart test](../tests/test_privacy.py) demonstrates. Detecting this requires independent evidence of the latest committed version outside the workspace. A privileged operator, changed patient identifiers or independent workspaces remain outside this safeguard.

## Ask a question

The workbench and local API share the same release function. Use `GET /api/study` for the fixed vocabulary, study definition, configured minimum and verification flags. The service exposes only the listed UI assets and aggregate endpoints. Rows, operator files, source statistics, user-defined SQL and study history stay private. A user can follow an external link to the home page. Cross-site API calls are refused.

Use `POST /api/count` with `Content-Type: application/json` and one UTF-8 object of at most 2,048 bytes. Omit URL parameters, duplicate keys and repeated origin or content-type headers. This question asks about results on days 30 through 90 inclusive.

```json
{
  "diagnosis": "44054006",
  "drug": "metformin",
  "min_age": 18,
  "lab": "4548-4",
  "threshold": "5.7",
  "op": "gt",
  "unit": "%",
  "after": true,
  "min_days": 30,
  "max_days": 90
}
```

- At least one of `diagnosis`, `drug` and `lab` must be present. Every active condition must match the same patient. A diagnosis can be a 6–18 digit SNOMED code without a leading zero. Custom codes are checked for format and matched exactly. The service does not verify them against a terminology server. Medications use the reviewed generic vocabulary. `min_age` applies to the first drug start.
- A numeric laboratory predicate takes a code, canonical unit, decimal and comparison. Use `gt`, `gte`, `lt`, `lte` or `eq`. The supported precision is 14 integer digits and 10 fractional digits. A quoted fixed-point decimal avoids browser number rounding. The API also accepts JSON numbers within the same precision.
- `after` needs both a drug and lab. Day zero is excluded. The lower bound defaults to one day. The upper bound defaults to no limit. Explicit limits range from 1 to 36,500. The UI offers starts at day 1, 30 or 90, a custom first day and an optional last day. Both bounds are inclusive.
- A release includes `status`, `count`, the interpreted `definition` and a short `receipt` label based on the wording and policy version. Unreviewed diagnosis codes appear as **Custom SNOMED diagnosis**. Their receipt also depends on the code and a workspace secret, so separate custom queries can be distinguished without repeating an unreviewed value. Short labels can collide. They do not authenticate a result or identify a dataset.
- A withheld result returns only `{"status":"withheld"}` with HTTP 200. It can also indicate unresolved evidence for a drug. Malformed requests return `invalid` with HTTP 400. Processing failures return `unavailable` with HTTP 503. The API does not echo errors or give retry hints.
- `POST /api/demo` accepts only `{}`. It builds, tests and discards the controlled example. It does not change the study ledger or let the caller supply records.
- `POST /api/history-test` also accepts only `{}`. It runs a separate three-question example on derived records. The response contains the two pairwise decisions as booleans and the actual release decisions. The withheld count is omitted. [Example response](../reports/history-test.json).

## Scope

This is a localhost demonstration for synthetic data. The trusted operator can inspect the clinical store. Anyone with access to that machine may reach the loopback endpoint. There is no user authentication, transport protection for remote users, privacy budget, formal differential privacy proof, guarantee against attribute inference, or clinical validation. A conservative refusal can change the utility of later requests. In the two constructed workloads, the plain threshold accepted five questions, while the full rule allowed four in one order and three in the other. Do not deploy this interface against patient records.
