<p align="center">
  <a href="https://second-query-dumroo.vercel.app/"><img src="docs/second-query.png" alt="Second Query · Mini Clinical Data Platform · Dumroo Hackathon 2026, Problem 3. Built with Python, DuckDB, FastAPI, Next.js and Three.js. Hosted on Vercel." width="100%"></a>
</p>

<p align="center">
  <strong><a href="https://second-query-dumroo.vercel.app/">Live demo</a></strong> &nbsp; · &nbsp;
  <a href="https://second-query-dumroo.vercel.app/workbench.html#sandbox">Try a query</a> &nbsp; · &nbsp;
  <a href="https://second-query-dumroo.vercel.app/Second-Query.mp4">Watch in 81 seconds</a> &nbsp; · &nbsp;
  <a href="deliverables/Second-Query.pdf">One-page proposal</a> &nbsp; · &nbsp;
  <a href="docs/judge.md">Judge walkthrough</a>
</p>

# Second Query

**66 of 3,539 synthetic patients qualified.** A DuckDB query and an independent calculation over the original CSVs agreed on every qualifying patient and every first metformin date. Both paths reached the same result across three imports.

Second Query lets researchers count patients without opening individual records. It also checks what someone could learn by comparing answers. Two counts that look safe on their own can reveal a single person by subtraction.

[![Recorded study showing the 66-patient result, its receipt and all three clinical criteria](docs/workbench.png)](https://second-query-dumroo.vercel.app/workbench.html#study)

## Benchmark highlights

| What we checked | Measured result |
| :--- | :--- |
| [Input reconciliation](docs/results.md) | **1,891,032 rows** accounted for across all four source files. |
| [Medication mapping](docs/ingest.md) | **371,210 of 371,210 prescriptions** matched reviewed products. The importer expanded 51,277 combination prescriptions into their ingredients. |
| [Date integrity](reports/benchmark.json) | **1,927,193 stored facts** checked. Each person's dates shifted together, preserving missing values and age at first exposure. |
| [Reproducibility](secondquery/reference.py) | **3 of 3 imports** matched the CSV calculation. Fresh import took **23.09 s**, a renamed folder **20.22 s** and unshifted dates **19.96 s**. |
| [Regression tests](reports/tests.json) | **147 of 147 passed**, including the full dataset, with zero skips. |
| [Chrome](reports/browser.json) and [Edge](reports/browser-edge.json) | **160 checks passed**, 80 per browser, across desktop and emulated phone layouts. Tests cover live interactions and simulated responses. |
| [Sandbox parity](reports/practice.json) | **621 of 621 decisions** agreed with the Python pipeline across 11 query histories. |

### How quickly does it answer?

| Local API query | Median | 95th percentile |
| :--- | ---: | ---: |
| Full metformin and HbA1c study | **24.54 ms** | **27.39 ms** |
| Diabetes diagnosis alone | **11.11 ms** | **12.03 ms** |

All **50 timed study requests finished in under 30 ms**. Each query had five warmups followed by 50 serial, in-process requests, including the database lookup and release decision. The full benchmark took **67.98 s** for three imports and two privacy exercises. Peak process memory was **1.61 GiB**.

Measured locally on Windows 11 with Python 3.14.7, a Ryzen 9 5900HX and four DuckDB threads. [Methodology](docs/benchmarks.md) · [Full results](docs/results.md) · [Machine-readable measurements](reports/benchmark.json)

## Try to isolate one person

Open the [sandbox](https://second-query-dumroo.vercel.app/workbench.html#sandbox). Leave the preset in place, then change only the HbA1c threshold. These **40 practice cases** are separate from the study. The browser keeps their history in memory.

| Step | HbA1c | Answer | What changed |
| :--- | :--- | :--- | :--- |
| 1 | Above 5.7% | **20** | Both groups meet the minimum of ten. |
| 2 | Above 6% | **Withheld** | Comparing this answer with the first would expose a group smaller than ten. |
| 3 | Above 7% | **10** | Every nonempty group still has at least ten people. |

**Why the whole history matters.** In a separate [80-person experiment](https://second-query-dumroo.vercel.app/workbench.html#history), two questions each return 40. A third passes either comparison alone. Second Query checks the intersections and complements formed by **both** previous answers and catches the unsafe split. [Inspect the recorded decisions](reports/history-test.json).

The [privacy lab](https://second-query-dumroo.vercel.app/workbench.html#lab) also caught **all four invalid inputs** — an impossible date, the wrong unit, an unknown patient and a request for an identifier. [Input checks](reports/demo.json) · [Release rule and scope](docs/release-policy.md) · [Ledger implementation](secondquery/ledger.py)

## How the study counts patients

1. **Diagnosis** — Type 2 diabetes, SNOMED CT `44054006`, recorded on any date.
2. **First exposure** — Find the earliest prescription containing metformin, including combination products. Check age **on that day**. The person must already be 18. A later refill cannot change the first start.
3. **Later measurement** — At least one HbA1c result, LOINC `4548-4` in percent, must be **strictly above 5.7%** on a later calendar day. A subsequent normal result leaves an earlier qualifying result valid.

The [query engine](secondquery/query.py) and [independent CSV reader](secondquery/reference.py) compare membership and dates before the app releases the study count. The local workbench also lets you search **114 numeric lab tests** and set a time window. For days 30–90, choose **At least 30 days after start** and enter **90** in **Within**.

## Verify the evidence

From the repository root, run this with Python 3.12–3.14. The recorded evidence check needs only the standard library and works offline.

```sh
python -m tools.verify_evidence
```

The [checker](tools/verify_evidence.py) verifies hashes for 17 measured code and dependency files, the video, the proposal and the sandbox logic. It reconciles the published counts, timings and test results. To compute the cohort again from the original CSVs, run the local app below.

## Run locally

Use 64-bit Python 3.12–3.14. Download the synthetic data linked on page one of the [Dumroo clinical brief](https://xazzsjczyjrggfokgowy.supabase.co/functions/v1/hackathon-materials/brief/f97537e1f7d63eb1a56983e4d5ef1ead9032ec2a12f1e899573f42f5e2d1dbee.pdf?name=Dumroo-Hackathon-3-Clinical-Data-Platform). Extract the folder containing `patients.csv`, `conditions.csv`, `medications.csv` and `observations.csv`. Keep these files outside version control.

```sh
python -m venv .venv
```

Activate with `.\.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` on macOS and Linux.

```sh
python -m pip install -r requirements.txt
python -m secondquery --data "path/to/coherent-clinical-data-csv"
```

After the startup checks, open **[127.0.0.1:8765](http://127.0.0.1:8765)**. The app runs locally without accounts, API keys or an external database. Use synthetic data only. Keep the `.secondquery` workspace private and preserve its release history.

<details>
<summary><strong>Terminal mode, new folders and operator audit</strong></summary>

- For a terminal-only run, append `--no-serve --demo`. It prints one JSON receipt with the study result, the four bad-input decisions and both isolated privacy experiments.
- To compare against unshifted dates, stop the server and rerun with `--no-shift`. The study uses the same release history.
- To try new patients, stop the server, change `--data` and rerun. Every run reads the files again. New, disjoint patient keys can share the workspace. A changed dataset overlapping a prior population requires operator review. This prevents silent resets between related snapshots.
- After import, open `.secondquery/audit.html` locally as the operator. Check the four file summaries for per-rule counts and rejection totals. Expand the lists to see rules with no matches. The same figures are in `audit.json`. These files stay beside the key, history and clinical store in the private workspace. Never distribute this directory, serve it, or discard it to retry a denied query. Use one operator and one workspace per study. Choose `--port` if the local port is occupied.

[Local study](deliverables/Study.png) · [Privacy lab](deliverables/Privacy-Lab.png) · [History test](deliverables/History-Test.png)

</details>

<details>
<summary><strong>Run the test suite and reproduce the benchmarks</strong></summary>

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

Use the Dumroo dataset for the measured benchmark. Check the skip count to confirm the data-dependent tests ran. With the server running, use a separate terminal in the same environment to check desktop and mobile layouts.

```sh
python -m tools.browser_test --channel chrome
python -m tools.browser_test --channel msedge --report .private/browser-edge.json --screenshots .private/screenshots-edge
```

</details>

<details>
<summary><strong>Build and test the Next.js preview</strong></summary>

The hosted site uses published aggregates for the study, privacy lab and history test. The interactive sandbox has its own small vocabulary and 40 practice cases. A reload clears the practice history. No clinical files are served. The 3D scene is illustrative.

Install the Python runtime above, Node.js 20.9 or later and npm. Run these commands from the project root.

```sh
npm ci --prefix hosted
python -m tools.build_preview hosted/public
npm run build --prefix hosted
npm start --prefix hosted -- --hostname 127.0.0.1
```

Open [127.0.0.1:3000](http://127.0.0.1:3000). With the development dependencies and Chrome installed, run `python -m tools.verify_preview http://127.0.0.1:3000 preview.json` from a second terminal in the activated environment. With the test variables set, `python -m tools.verify_practice` compares the sandbox decisions with the Python implementation.

</details>

## Project notes

[Project data and evidence (JSON)](https://second-query-dumroo.vercel.app/info.json) includes benchmark samples, individual test results, the acceptance matrix, engineering changes and reproducible checks. The [builder](tools/project_info.py) assembles it from reviewed public files.

[Architecture and AI use](docs/engineering.md) · [Ingestion policy](docs/ingest.md) · [Release policy and API](docs/release-policy.md) · [Video download](deliverables/Second-Query.mp4) · [Transcript](docs/transcript.md)

Built for **Dumroo Hackathon 2026 · Problem 3 · Mini Clinical Data Platform**. Dumroo supplied a synthetic subset of the [MITRE Coherent Data Set](https://registry.opendata.aws/synthea-coherent-data/) by Walonoski et al., licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). We normalized events, replaced identifiers, shifted dates and derived controlled test cases. The public project contains aggregate results and no source records.

[Instrument Sans and IBM Plex Mono](secondquery/static/fonts/) · [Instrument Serif](https://github.com/google/fonts/tree/main/ofl/instrumentserif) · [Technology marks from Simple Icons](https://github.com/simple-icons/simple-icons)
