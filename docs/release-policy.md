# What changes after the first answer?

Suppose a researcher knows which person falls between two thresholds. Both resulting counts can clear a floor of 10. If their difference is one, subtraction can reveal whether that person also has the condition under study. [OpenSAFELY’s guidance on differencing](https://docs.opensafely.org/outputs/sdc/) motivated the additional check. The implementation here is a small study-specific experiment.

## One shared history

1. Start with one group containing every retained patient. A group represents identical membership in every count released so far.
2. Evaluate the requested criteria in private. Refuse an empty result or one smaller than 10.
3. For each existing group, split its members into matches and nonmatches. Withhold the answer if **any nonempty piece** would contain fewer than 10 people. This includes complements.
4. Otherwise replace the groups with their refined pieces. Commit the change before returning the count. A denial leaves the old partition intact.

After a release each nonempty group still has at least 10 members by construction. Any nonempty set obtained by intersecting, uniting or complementing released predicates within this population is a union of these groups. This argument concerns the released predicates only. It says nothing about inference from outside knowledge, a sequence of refusals or timing.

[The privacy tests](../tests/test_privacy.py) include a third question whose intersections with either preceding question appear safe. Their joint intersections fail. The randomized test independently rebuilds the membership vector for each person after every proposal and checks the decision against the partition algorithm.

Keeping the partition costs linear space in the patient population for one snapshot. Each decision scans that partition. The ledger uses SQLite writer transactions across connections and a signed record per snapshot. The service serializes DuckDB access within one process. Two simultaneous requests cannot independently spend the same split. The history contains pseudonyms and is restricted to the operator.

Changing the browser, order of fields, source folder name or date mode cannot clear history. Source bytes identify the snapshot. An overlap index prevents changed bytes from creating a second history for the same patient keys. The operator must preserve the key, ledger and storage permissions. The integrity check catches inconsistent state but cannot detect a complete rollback to an authentic earlier backup. A privileged operator or a second machine with an independent workspace could bypass the check.

## Ask a question

The workbench and local API share the same release function. Use `GET /api/study` for the fixed vocabulary, study definition, configured minimum and verification flags. There is no endpoint for rows, files, source statistics, user-defined SQL or history. For each request use `POST /api/count`, `Content-Type: application/json` and one object. For example, ask about results on days 30 through 90 inclusive.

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

- At least one of `diagnosis`, `drug` and `lab` must be present. Every active condition must match the same patient. A diagnosis can be a 6–18 digit SNOMED code. Medications use the reviewed generic vocabulary. `min_age` applies to the first drug start.
- A numeric laboratory predicate takes a code, canonical unit, decimal and comparison. Use `gt`, `gte`, `lt`, `lte` or `eq`. A quoted decimal avoids browser number rounding. The supported precision is 14 integer digits and 10 fractional digits.
- `after` needs both a drug and lab. Day zero is excluded. The lower bound defaults to one day. The upper bound defaults to no limit. Explicit limits range from 1 to 36,500. The UI offers starts at day 1, 30 or 90 and a custom last day.
- A release includes `status`, `count`, the interpreted `definition` and a short `receipt` label. That label identifies the wording and policy version, not the dataset or the answer. It is neither an authentication token nor evidence of identity.
- A withheld result returns only `{"status":"withheld"}` with HTTP 200. It can also indicate unresolved evidence for a drug. Malformed requests return `invalid` with HTTP 400. Processing failures return `unavailable` with HTTP 503. The API does not echo errors or give retry hints.
- `POST /api/demo` accepts only `{}`. It builds, tests and discards the controlled example. It does not change the study ledger or let the caller supply records.

## Scope

This is a localhost demonstration for synthetic data. The trusted operator can inspect the clinical store. Anyone with access to that machine may reach the loopback endpoint. There is no user authentication, transport protection for remote users, privacy budget, formal differential privacy proof, guarantee against attribute inference, or clinical validation. A conservative refusal can change the utility of later requests. In the two constructed workloads, the plain threshold accepted five questions, while the full rule allowed four in one order and three in the other. Do not deploy this interface against patient records.
