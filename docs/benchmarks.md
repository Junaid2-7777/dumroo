# Reproducing the benchmark

The [results](results.md) use the last completed attempt in the [JSON report](../reports/benchmark.json). Its elapsed time was 67.976223 seconds. Check that `status` is `passed` and both `unchanged_code` and `scratch_removed` are true. Compare the interpreter, package versions and file hashes with the release under review. The report preserves earlier probes, interrupted runs and an attempt during which code changed. Exclude those from current performance claims.

## Run locally

Use the four supplied synthetic CSVs in their own directory. The [benchmark](../tools/benchmark.py) requires the development dependencies. From the repository root, in an activated Python environment, run the following commands after substituting the input directory.

```sh
python -m pip install -r requirements-dev.txt
python -m tools.benchmark --data "path/to/coherent-clinical-data-csv" --output ".private/benchmark.json"
```

Installation can require internet access. The benchmark uses local files and an in-process HTTP client. It needs no external server, model or paid service. The command appends each attempt to a compatible report. Keep new reports local until reviewed.

This harness expects the supplied synthetic study, four populated tables and an approved preset answer. For a replacement dataset, use the [normal launcher](judge.md). A valid withheld decision on a small replacement population would fail the benchmark's preset-release requirement. Never create a separate history to retry a refused question.

## What must agree

The first import creates a temporary workspace and a random study key. The second reads the same bytes under a path containing spaces, using hard links where supported and copies otherwise. The third reads the original folder with date shifting disabled. All three rebuild the database and share one release history.

1. **Reconcile the four files.** `audited_rows` checks that logical row numbers run from one through the input total without gaps or duplicates. It recounts terminal outcomes and stored facts. Retained rows must produce facts, rejected rows must have reasons and removed repeats must point to an earlier retained row. A combination prescription creates one fact for each distinct ingredient. The harness checks the uniqueness of each prescription and ingredient pair.
2. **Compare the study.** Each preparation checks the exact qualifying set and every first recorded metformin date against an [independent CSV calculation](../secondquery/reference.py), allowing for each person's date offset. A shared misunderstanding could affect both implementations. The [semantic tests](../tests/test_semantics.py) deliberately change membership while holding the count fixed.
3. **Replay the release.** The harness asks the official question through `Study.count`. Both replays must preserve the receipt, membership, source fingerprint, row totals and release history file. The report includes only an approved clinical answer. The harness compares membership sets and history digests privately.
4. **Check every shifted fact.** The harness saves a temporary copy of the second store and compares it with the third. `compare_all_dates` derives each person's displacement from the two birth dates and requires a nonzero magnitude of at most 182 days. It joins facts by person and source ordinal, adding ingredient for medication facts. It checks each date against the same displacement, preserves missing values, and compares non-date fields such as age at first start and numeric lab value. The `all_dates` section reports fact totals and consistency by file. A [mutation test](../tests/test_judge_operator.py) changes a date outside the qualifying group and requires the comparison to fail.

## Interpreting timings

| JSON field | Measurement |
| --- | --- |
| `imports[].prepare_s` | Wall time from calling preparation until the study is ready. Includes input checks, import, independent comparison and opening the published store. |
| `imports[].phases_s` | Internal timings through finalization. They stop before writing the audit report and reopening the database. |
| `imports[].first_count_ms` | First direct count after each preparation. The fresh run commits a new release. Later runs replay it. |
| `imports[0].api` | Serial FastAPI TestClient requests to `POST /api/count`, first the official question, then a diagnosis-only question. Each block has five warm-ups followed by fifty timed calls. |
| `process_peak_rss_bytes` | OS-reported peak resident memory for the entire benchmark process, including Python, DuckDB and the client. |
| `imports[].resources` | Sampled resident memory and logical sizes of files in the study workspace, with a 50 ms wait between samples. Also records final workspace bytes. |

For the fresh study, the harness also computes the diagnosis-only set from the raw patient and condition files. It checks exact membership before timing. Every response must return HTTP 200 with caching disabled. Official replays must match the approved receipt. A diagnosis-only response must be either a uniform refusal or the correct approved count and definition. All repetitions must agree. Both questions were released in the recorded run.

The timer uses a monotonic performance counter. API samples include JSON encoding and decoding, request validation, query evaluation and the ledger. Sort the fifty timed samples and take ranks 25 and 48 for p50 and p95. The measurements exclude browser rendering, network transit and concurrent traffic.

These are sequential local runs on one machine. A fresh workspace can benefit from the operating system's file cache. Background load and random date shifts can affect timings and compression. Reimports can temporarily hold the previous and staged stores at once. Disk samples exclude the separate copy used for the date comparison, input files and dependencies. Samples can miss short spikes. The run does not measure installation time or establish performance on another machine.

## How much utility does history cost?

Two isolated copies of the same 80-person test fixture use deterministic variants of the supplied templates. The harness varies lab values and alternates measurements between days 30 and 120. Both question orders are fixed before execution. Both start with the official question.

1. **Thresholds first** asks for later HbA1c above 6%, 7% and 8%, then applies a 90-day window to the original question.
2. **Time first** asks the 90-day question before the same three stricter thresholds.

For each question the baseline checks only whether membership reaches the minimum. The actual study also checks the groups formed by prior releases. The `utility` section records how many questions each policy would allow and the fraction of baseline answers retained. It omits the underlying cohort sizes. This constructed workload illustrates the effect of order. It cannot predict how often a real research workload would encounter a refusal.
