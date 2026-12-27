# Reproducing the benchmark

[The JSON report](../reports/benchmark.json) contains the measurements. Read the last entry in `attempts` that has `status: passed`, `unchanged_code: true` and `scratch_removed: true`. Check its interpreter, package versions and file hashes against the version under review. A successful comparison can still have `unchanged_code: false` if files changed while the process was running. Exclude that attempt from performance claims. The report keeps interrupted attempts and development probes.

## Run locally

Use the four supplied synthetic CSVs in their own directory. The [benchmark](../tools/benchmark.py) requires the development dependencies. From the repository root, in an activated Python environment, run the following commands after substituting the input directory.

```sh
python -m pip install -r requirements-dev.txt
python -m tools.benchmark --data "path/to/coherent-clinical-data-csv" --output ".private/benchmark.json"
```

The installation step can require internet access. The benchmark uses local files and an in-process HTTP client. It needs no external server, model or paid service. The command appends each attempt to a compatible report. Keep reports local until reviewed. Use only the supplied synthetic study for this test. Creating a separate history to get another answer on a live study would defeat the privacy controls.

## What must agree

The first import creates a temporary workspace and a random study key. The second reads the same bytes under a path containing spaces, using hard links where supported and copies otherwise. The third reads the original folder with date shifting disabled. All three rebuild the database and share one release history.

* For each file, the harness recounts terminal outcomes in the audit table. It checks that logical row numbers run from one through the input total without gaps or duplicates, and that retained, removed and rejected rows sum to the input. The [importer](ingest.md) also checks materialized facts. A medication with several ingredients can produce several facts.
* Each preparation compares the exact qualifying set and every first metformin date with an [independent CSV calculation](../secondquery/reference.py), allowing for each person's date offset. A shared misunderstanding of the study definition could still affect both implementations. The [semantic tests](../tests/test_semantics.py) challenge boundaries and deliberately change membership.
* The harness requests the official result through `Study.count`. The two replays must preserve the receipt, private membership, source fingerprint, row totals and release history file. Only the approved receipt is included as a clinical answer. Private membership sets and history digests stay in memory.

## Interpreting timings

| JSON field | Measurement |
| --- | --- |
| `imports[].prepare_s` | Wall time from calling preparation until the study is ready. Includes input checks, import, independent comparison and opening the published store. |
| `imports[].phases_s` | Internal timings through finalization. They stop before writing the audit report and reopening the database. |
| `imports[].first_count_ms` | First direct count after each preparation. The fresh run commits a new release. Later runs replay it. |
| `imports[0].api` | Serial FastAPI TestClient requests to `POST /api/count`, first the official question, then a diagnosis-only question. Each block has five warm-ups followed by fifty timed calls. |
| `process_peak_rss_bytes` | OS-reported peak resident memory for the entire benchmark process, including Python, DuckDB and the client. |
| `imports[].resources` | Sampled resident memory and logical sizes of files in the study workspace, with a 50 ms wait between samples. Also records final workspace bytes. |

The timer uses a monotonic performance counter. API samples include JSON encoding and decoding, request validation, query evaluation and the ledger. Each response must return HTTP 200 with caching disabled. Official replays must match the approved receipt. A valid policy refusal is a completed response. Sort the fifty timed samples and take ranks 25 and 48 for p50 and p95. The measurements exclude browser rendering, network transit and concurrent traffic.

These are sequential local runs on one machine. A fresh workspace can benefit from the operating system's file cache. Background load and random date shifts can affect timings and compression. Reimports can temporarily hold the previous and staged stores at once. Disk samples exclude input files and dependencies and can miss short spikes. The run does not measure installation time or establish performance on a clean machine.

## How much utility does history cost?

Two isolated copies of the same 80-person test fixture use deterministic variants of the supplied templates. The harness varies lab values and alternates measurements between days 30 and 120. Both question orders are fixed before execution. Both start with the official question.

1. **Thresholds first** asks for later HbA1c above 6%, 7% and 8%, then applies a 90-day window to the original question.
2. **Time first** asks the 90-day question before the same three stricter thresholds.

For each question the baseline checks only whether membership reaches the minimum. The actual study also checks the groups formed by prior releases. The `utility` section records how many questions each policy would allow and the fraction of baseline answers retained. It omits the underlying cohort sizes. This constructed workload illustrates the effect of order. It cannot predict how often a real research workload would encounter a refusal.
