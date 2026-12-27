# Second Query

**Dumroo Hackathon 2026 · Problem 3 · Mini Clinical Data Platform**

[Live demo](https://second-query-dumroo.vercel.app/) · [81-second video](https://second-query-dumroo.vercel.app/Second-Query.mp4) · [One-page proposal](deliverables/Second-Query.pdf) · [Judge walkthrough](docs/judge.md) · [Measured results](docs/results.md)

**66 distinct patients qualified** for the metformin and HbA1c study. DuckDB and an independent CSV calculation agreed on every qualifying person and every first metformin date. Both recalculate from the folder you supply.

What can a second count reveal about the first? Two large counts can differ by just one person. Second Query checks each proposed answer against the groups created by **all** earlier releases. In the [three-question example](reports/history-test.json), two answers of 40 are safe under the rule. A third would isolate a small group, even though it passes both pairwise checks. The service withholds it.

| To review | Start here |
| --- | --- |
| Change the question in a browser | [Try the sandbox](https://second-query-dumroo.vercel.app/workbench.html#sandbox) on 40 separate practice cases. The website replays the study and both privacy experiments. |
| Check the implementation | [Query](secondquery/query.py) · [Independent CSV check](secondquery/reference.py) · [Release rule](docs/release-policy.md) · [Engineering and AI use](docs/engineering.md) |
| Inspect the measurements | [1,891,032 input rows](docs/results.md) · [1,927,193 stored facts checked](reports/benchmark.json) · [147 tests](reports/tests.json) · [621 practice decisions](reports/practice.json) |
| Review offline | [Download the video](deliverables/Second-Query.mp4) · [Read the transcript](docs/transcript.md) |

### Check the evidence without the dataset

From the project root, run this with Python 3.12–3.14. No packages or network access are required.

```sh
python -m tools.verify_evidence
```

The [checker](tools/verify_evidence.py) compares 17 measured source and dependency files with the benchmark hashes, checks the video, PDF and practice script, and reconciles recorded totals, timings and test outcomes. This checks consistency within the release. To reproduce the result on the CSVs, follow the steps below.

![Local workbench showing the study criteria and released count](deliverables/Study.png)

## Run it

Use 64-bit Python 3.12–3.14 in a new virtual environment. The measured environment was Python 3.14 on Windows. Get the linked synthetic dataset from page one of the [Dumroo clinical brief](https://xazzsjczyjrggfokgowy.supabase.co/functions/v1/hackathon-materials/brief/f97537e1f7d63eb1a56983e4d5ef1ead9032ec2a12f1e899573f42f5e2d1dbee.pdf?name=Dumroo-Hackathon-3-Clinical-Data-Platform). Extract it locally. Keep the CSVs outside version control.

```sh
python -m venv .venv
```

Activate with `.\.venv\Scripts\Activate.ps1` on PowerShell or `source .venv/bin/activate` on macOS and Linux. Install the pinned runtime, then point the launcher at the extracted folder.

```sh
python -m pip install -r requirements.txt
python -m secondquery --data "path/to/coherent-clinical-data-csv"
```

Point `--data` at the folder containing `patients.csv`, `conditions.csv`, `medications.csv` and `observations.csv`. After the study checks finish, open [127.0.0.1:8765](http://127.0.0.1:8765). No network service, model, account, API key or database setup is required for execution. The local operator controls the files. Researchers use the browser. Use synthetic records only.

- For a terminal-only run, append `--no-serve --demo`. It prints one JSON receipt with the study result, the four bad-input decisions and both isolated privacy experiments.
- To compare against unshifted dates, stop the server and rerun with `--no-shift`. The study uses the same release history.
- To try new patients, stop the server, change `--data` and rerun. Every run reads the files again. New, disjoint patient keys can share the workspace. A changed dataset overlapping a prior population requires operator review. This prevents silent resets between related snapshots.
- After import, open `.secondquery/audit.html` locally as the operator. Check the four file summaries for per-rule counts and rejection totals. Expand the lists to see rules with no matches. The same figures are in `audit.json`. These files stay beside the key, history and clinical store in the private workspace. Never distribute this directory, serve it, or discard it to retry a denied query. Use one operator and one workspace per study. Choose `--port` if the local port is occupied.

## What counts

The study requires diagnosis **44054006** on any date. Find the earliest metformin-containing prescription first, then check whether the patient was at least 18 on that date. A refill after the eighteenth birthday cannot rescue an earlier start. At least one HbA1c observation **4548-4** in percent must exceed **5.7** on a later calendar day as written. Exactly 5.7 and later hours of the start day both fail. A later normal result leaves an earlier qualifying result valid.

The local store reconciled **1,891,032 rows**. It kept all 3,539 patient records, 35,874 diagnoses and 371,210 medication rows. Of 1,480,409 observations, it kept 1,464,490, removed 1,249 exact repeats and quarantined 14,670 incompatible units. Each rejected row has a private reason. See the [mapping and audit policy](docs/ingest.md).

To explore another question, use **Find** beside **Lab test**. Search 114 numeric tests by name or LOINC code. Check the unit before changing the threshold. To ask about days 30 through 90, select **At least 30 days after start** and enter **90** in **Within**. Restoring the preset retains the history.

## Try to isolate someone

Select **Privacy lab** and choose **Begin test**, **Check follow-up**, then **Check wider split**. This uses a controlled population derived from the supplied file templates. Its release history is separate. The lab also tries a wrong unit, April 31, a missing patient reference and an identifying field.

![The isolated lab shows a permitted answer, a withheld answer, a useful alternative and four rejected inputs](deliverables/Privacy-Lab.png)

A floor of 10 alone allows subtraction between nearly identical groups. Second Query tests every intersection and complement created by prior releases. In this demonstration it returns **20**, withholds the close follow-up, then returns **10**. A useful answer can still be refused, and a refusal can give clues. [Read the rule, limitations and API](docs/release-policy.md).

Open **History test** to see why checking each previous answer separately can fail. In a separate 80-person example, both earlier questions return 40. A third question passes each comparison in isolation. With both answers on record, the engine withholds it. The [recorded test](reports/history-test.json) includes both comparisons and the three decisions.

![History test comparing two pairwise checks against the complete release history](deliverables/History-Test.png)

## Verify or extend it

```sh
python -m pip install -r requirements-dev.txt
```

Set these variables in PowerShell, replacing the example data path.

```powershell
$env:SQ_DATA = "path/to/coherent-clinical-data-csv"
$env:SQ_FULL_TEST = "1"
$env:SQ_REPORT = ".private/tests.json"
```

On macOS or Linux use the equivalent shell command.

```sh
export SQ_DATA="path/to/coherent-clinical-data-csv" SQ_FULL_TEST=1 SQ_REPORT=".private/tests.json"
```

Then run both checks from the project root.

```sh
python -m pytest -q
python -m tools.benchmark --output .private/benchmark.json
```

Missing data skips the tests that need the source. Check the skip count. The benchmark runs three complete imports and two query orders on test populations. With the server running and Chrome installed, `python -m tools.browser_test --channel chrome` checks desktop and mobile layouts. [Benchmark methodology](docs/benchmarks.md) · [Tests](reports/tests.json) · [Browser results](reports/browser.json) · [AI decisions and limitations](docs/engineering.md).

## Inspect the optional Next.js preview

The hosted presentation and the local workbench share the form controls. The browser exercise has its own fixed vocabulary, temporary partition and explicitly labeled counts. It reads no clinical files. Reloading clears only the practice history. The two privacy demonstrations on the website replay measured responses from the Python application.

With the development dependencies, Chrome and the variables above, run `python -m tools.verify_practice`. It compares 621 decisions across 11 query histories with the Python implementation on the same derived cases. [Recorded comparison](reports/practice.json). The preview builder uses only the published measurement files and approved static assets. To reproduce it locally, install Node.js and npm, then run the following from the project root.

```sh
npm ci --prefix hosted
python -m tools.build_preview hosted/public
npm run build --prefix hosted
npm start --prefix hosted -- --hostname 127.0.0.1
```

Open [127.0.0.1:3000](http://127.0.0.1:3000). To exercise the production build from another terminal, run `python -m tools.verify_preview http://127.0.0.1:3000 .private/preview.json` with Chrome available. The 3D scene is illustrative. The geometry has no relationship to any individual or study measurement.

## Credits

Built for Dumroo Hackathon 2026, Problem 3. The [MITRE Coherent Data Set](https://registry.opendata.aws/synthea-coherent-data/) by Walonoski et al. is licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Dumroo supplied the synthetic subset. We normalize events, replace identifiers, shift dates, derive controlled test cases and present approved aggregates. No records are distributed. Instrument Sans and IBM Plex Mono ship locally with their [font licenses](secondquery/static/fonts/).
