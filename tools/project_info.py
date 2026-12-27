"""Assemble the public project record without reading a checkout's working data.

Only the reviewed documents, reports and distribution code named here contribute
to the response. Historical runs are separated from the measured release.
"""

import ast
import hashlib
import json
from collections import Counter
from pathlib import Path

from secondquery.api import LIMIT
from secondquery.ledger import MINIMUM
from secondquery.normalize import INGREDIENTS
from secondquery.query import DIAGNOSES, DRUGS, LABS, OFFICIAL, OPERATORS, Question
from tools.verify_evidence import check_benchmark, check_demonstrations, check_tests, require

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://second-query-dumroo.vercel.app"
REPO = "https://github.com/Junaid2-7777/dumroo"
RAW = "https://raw.githubusercontent.com/Junaid2-7777/dumroo/main/"
# This list is deliberately explicit. Working reports may contain diagnostics.
REPORTS = {
    "benchmark": "reports/benchmark.json",
    "python": "reports/tests.json",
    "chrome": "reports/browser.json",
    "edge": "reports/browser-edge.json",
    "practice": "reports/practice.json",
    "practice_cases": "docs/evidence/practice-cases.json",
    "privacy_lab": "reports/demo.json",
    "history_test": "reports/history-test.json",
    "acceptance": "docs/evidence/acceptance.json",
    "website": "docs/evidence/preview-checks.json",
    "operator": "reports/audit-ui.json",
    "interval": "reports/interval-ui.json",
    "rehearsal": "reports/rehearsal.json",
    "film": "reports/film.json",
    "proposal": "reports/proposal.json",
    "validation_history": "docs/evidence/validation-history.json",
}
NOTES = {"development": "docs/development.json", "improvements": "docs/improvements.json"}
GUIDES = ("results", "benchmarks", "ingest", "release-policy", "engineering", "judge", "transcript")
COMPONENTS = {
    "secondquery/__main__.py": "Loopback launcher and operator lease",
    "secondquery/study.py": "Staged import, independent verification and publication",
    "secondquery/ingest.py": "CSV validation, linkage, normalization and row accounting",
    "secondquery/normalize.py": "Ingredient recognition, units and source conventions",
    "secondquery/catalog.py": "Numeric lab vocabulary",
    "secondquery/reference.py": "Independent CSV membership and first-date calculation",
    "secondquery/query.py": "Typed question and parameterized DuckDB evaluation",
    "secondquery/ledger.py": "SQLite history, overlap checks and serialized release decisions",
    "secondquery/api.py": "Local request validation and aggregate response contract",
    "secondquery/audit.py": "Operator-only import report",
    "secondquery/fixtures.py": "Synthetic template exercises",
    "secondquery/history_test.py": "Three-query history demonstration",
    "secondquery/runtime.py": "Operator lock and workspace location checks",
    "secondquery/static/app.js": "Local study controls and shared browser interactions",
    "hosted/app/page.jsx": "Next.js overview and measured results",
    "hosted/app/chapters.jsx": "Study navigation, source breakdown and threshold explorer",
    "hosted/app/BloodScene.jsx": "Illustrative Three.js scene",
    "hosted/app/experience.jsx": "Motion and media controls",
    "hosted/index.html": "Recorded study, sandbox, privacy lab and history test",
    "hosted/passage.js": "Navigation, reduced motion and return behavior",
    "hosted/practice.js": "In-memory 40-case exercise",
    "hosted/ui.js": "Receipt views, benchmarks and tab transitions",
    "tools/benchmark.py": "Import, date comparison, query timing and utility experiments",
    "tools/browser_test.py": "Local browser check harness",
    "tools/verify_evidence.py": "Offline consistency and source hash checks",
    "tools/verify_practice.py": "Offline browser-to-Python comparison",
    "tools/verify_preview.py": "Production presentation and workbench checks",
    "tools/build_preview.py": "Presentation-only export",
    "tools/project_info.py": "Assembly and validation of this document",
}


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def source(path):
    data = (ROOT / path).read_bytes()
    return {
        "path": path,
        "url": RAW + path,
        "sha256": hashlib.sha256(data).hexdigest(),
        "bytes": len(data),
    }


# The pytest reporter strips parameters from the stored node name. Use the
# public scenarios in source order to describe each repeated function safely.
VARIANTS = {
    "test_I03_no_partial_generation": "missing file|empty file|missing header|duplicate header|broken quote|blank row|extra field|invalid encoding",
    "test_ambiguous_labels_cannot_certify_an_exposure": "negation|free suffix|no prefix|stopped drug|unknown co-ingredient|unmapped prefix|alternative ingredients|ampersand and unknown|plus and unknown|allergy",
    "test_corrupt_header_or_bare_quote_cannot_publish": "quote in header|null in header|bare quote in data",
    "test_transformation_denominators_and_chronology_warnings": "unshifted|shifted",
    "test_unidentified_product_can_block_a_later_refill_only_where_relevant": "before|missing|after|same day|negated",
    "test_live_handle_refuses_older_or_differently_split_copy": "older copy|divergent copy",
    "test_fresh_population_floor_is_enforced_for_every_predicate": "9|10|11",
    "test_p02_boundaries": "0|1|9|10|11|30|31|39|40",
    "test_p07_loss_of_partition_and_all_its_index_entries": "one study|additional study",
    "test_p07_live_handles_revalidate_workspace": "missing configuration|duplicate configuration|truncated binding|damaged binding|incomplete index|unknown version",
    "test_p07_failed_seal_rolls_back_prior_writes_and_allows_retry": "legacy|current",
    "test_uncertain_first_start_blocks_related_questions_only": "before birth|bad timestamp|bad code|conflicting label|conflicting code|ambiguous mixture|unrecognized component",
    "test_unexplained_reference_disagreement_is_fatal": "same count with different members|same members with different first date",
}


def test_index(reports):
    results = reports["python"]["results"]
    counts = Counter(row["name"] for row in results)
    scripts = {name.split("::")[0] for name in counts}
    lines = {}
    for path in sorted(scripts):
        require(path.startswith("tests/test_") and Path(path).parent == Path("tests"), "Test path")
        tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
        for fn in tree.body:
            if isinstance(fn, ast.FunctionDef) and fn.name.startswith("test_"):
                lines[path + "::" + fn.name] = fn.lineno
    require(set(counts) == set(lines), "Recorded tests and source disagree")
    seen = Counter()
    result = []
    for i, row in enumerate(results):
        key = row["name"]
        path, name = key.split("::")
        entry = {
            "id": f"PY-{i + 1:03d}",
            "result_index": i,
            "test": key,
            "source": REPO + "/blob/main/" + path + "#L" + str(lines[key]),
        }
        if counts[key] > 1:
            labels = VARIANTS[name].split("|")
            require(len(labels) == counts[key], "Parameter coverage")
            entry["scenario"] = labels[seen[key]]
        seen[key] += 1
        result.append(entry)
    return result


def validate_cases(reports):
    ids = {row["name"] for row in reports["python"]["results"]}
    cases = reports["acceptance"]["cases"]
    require(len({case["id"] for case in cases}) == len(cases) == 35, "Acceptance case IDs")
    for case in cases:
        require(case["exercised"] and set(case["tests"]) <= ids, "Unresolved acceptance test")
        require(
            case["evidence"] and set(case["evidence"]) <= set(REPORTS.values()), "Evidence link"
        )

    replay = reports["practice_cases"]
    original = reports["practice"]["attempts"][-1]
    require(replay["passed"] and replay["seed"] == original["seed"], "Parity replay")
    require(replay["script_sha256"] == original["script_sha256"], "Practice build")
    require(replay["checks"] == original["checks"], "Practice total")
    for history, group in zip(replay["histories"], original["runs"], strict=True):
        steps = history["steps"]
        require(history["name"] == group["name"], "Practice history")
        require(history["checked"] == len(steps) == group["checked"], "Practice case count")
        decisions = Counter(case["decision"] for case in steps)
        require(decisions == Counter(group["matched"]), "Practice outcome mix")
        for i, case in enumerate(steps, 1):
            require(case["matched"] and case["step"] == i, "Practice step")
            require(case["question"] in replay["questions"], "Question reference")
            fields = {"step", "question", "decision", "matched"}
            if case["decision"] == "released":
                fields.add("count")
                require(type(case["count"]) is int and case["count"] >= MINIMUM, "Release floor")
            require(set(case) == fields, "Unexpected fields in practice decision")
    for query in replay["questions"].values():
        require(
            set(query) <= set(Question.model_fields) | {"patient"}, "Unrecognized practice field"
        )
        if "patient" in query:
            require(query["patient"] == "forbidden", "Invalid-input control")
    web = reports["website"]
    preview = web["production_preview"]
    require(preview["passed"] and all(not r["errors"] for r in preview["runs"]), "Web replay")
    totals = {}
    for browser in web["production_transitions"]:
        checks = [s for profile in browser["profiles"] for s in profile["checks"]]
        require(len(checks) == browser["checks"] and browser["passed"], "Transition total")
        require(all(s["passed"] for s in checks), "Transition result")
        totals[browser["channel"]] = len(checks)
    return {
        "acceptance_scenarios": len(cases),
        "practice_histories": len(replay["histories"]),
        "preview_checks": sum(len(r["checks"]) for r in preview["runs"]),
        "transition_checks": totals,
    }


def study_info(run):
    return {
        "question": "How many patients with type 2 diabetes were at least 18 at first metformin exposure and had HbA1c above 5.7% on a later day?",
        "preset": OFFICIAL.model_dump(exclude_none=True),
        "result": run["official"],
        "eligibility": [
            "Count distinct patients with SNOMED CT 44054006 on any date.",
            "Use the first metformin-containing prescription, including combination products. Check calendar age at that first start before shifting dates. A refill cannot change that age.",
            "Require at least one LOINC 4548-4 measurement in percent strictly above 5.7 on a later calendar day. Same-day times and exactly 5.7 do not qualify.",
        ],
        "verification": "DuckDB and the independent Python CSV path compare every member and every first metformin date. The benchmark repeats this with a renamed input folder and with date shifting disabled.",
        "data": {
            "name": "Dumroo synthetic subset of the MITRE Coherent Data Set",
            "attribution": "Walonoski et al.",
            "source": "https://registry.opendata.aws/synthea-coherent-data/",
            "license": "https://creativecommons.org/licenses/by/4.0/",
            "processing": "Normalize events, replace identifiers, shift dates by person and derive isolated exercises from supplied templates.",
            "rows_by_file": run["imports"][0]["rows"],
            "row_balance": "input = retained + removed + rejected. A retained prescription can produce multiple ingredient facts.",
            "date_checks": run["all_dates"],
        },
        "release_rule": {
            "minimum": MINIMUM,
            "algorithm": run["environment"]["policy"],
            "steps": [
                "Evaluate the criteria locally. Refuse an empty group or one below the minimum.",
                "Split each group formed by the entire history of released predicates into matches and nonmatches.",
                "Withhold if any nonempty piece falls below the minimum, including complements.",
                "Commit a permitted refinement before returning the count. Refusals leave the release partition unchanged.",
            ],
            "examples": {
                "privacy_lab": "40 controlled cases. Two useful releases with an unsafe intermediate threshold withheld. Four independent input controls.",
                "history_test": "80 controlled cases. The third predicate passes either pairwise comparison alone. The complete history detects the small joint group.",
                "sandbox": "40 browser practice cases, two diagnoses, two drugs and one lab. History survives tab changes and clears on reload.",
            },
        },
    }


def benchmarks(run):
    first = run["imports"][0]
    return {
        "source": "reports.benchmark.attempts[-1]",
        "measured_at": run["ended_utc"],
        "scope": "Local synthetic workload. In-process serial FastAPI calls include the database and release decision. Installation, network transit and rendering are outside the measurements.",
        "protocol": run["protocol"],
        "imports": [
            {
                key: item[key]
                for key in ("scenario", "prepare_s", "first_count_ms", "store_bytes", "reference")
            }
            for item in run["imports"]
        ],
        "api_ms": {
            key: {
                "samples": len(result["timed_ms"]),
                "min": min(result["timed_ms"]),
                "median": result["p50_ms"],
                "p95": result["p95_ms"],
                "max": max(result["timed_ms"]),
                "exact_members_matched": result["exact_members_matched"],
            }
            for key, result in first["api"].items()
        },
        "elapsed_s": run["elapsed_s"],
        "peak_process_bytes": run["process_peak_rss_bytes"],
        "order_experiments": run["utility"],
        "interpretation": "The order experiments compare two fixed sequences on constructed populations. They demonstrate the usefulness cost of the history rule, not a general refusal rate.",
        "history": "reports.benchmark includes every benchmark attempt, exact call samples, environment, warmups, file timings, row audits, development failures and interruptions. Only the final validated attempt supplies the summary.",
    }


def api_info():
    return {
        "scope": "Local application only. The hosted workbench cannot call the clinical API.",
        "base_url": "http://127.0.0.1:8765",
        "endpoints": {
            "GET /api/study": "Preset, vocabulary, configured minimum and check flags.",
            "POST /api/count": "One typed question. All filters must hold for the same person.",
            "POST /api/demo": "An empty JSON object runs the isolated privacy lab.",
            "POST /api/history-test": "An empty JSON object runs the isolated three-question test.",
        },
        "request": {
            "max_body_bytes": LIMIT,
            "content_type": "application/json",
            "schema": Question.model_json_schema(),
            "constraints": [
                "Choose a diagnosis, medication, numeric result or combination. Extra fields, duplicate keys and URL parameters are rejected.",
                "Age attaches to the earliest start of the chosen drug. Custom diagnosis codes are matched exactly without terminology validation.",
                "Supply lab, unit, operator and threshold together. Decimal values support 14 integer digits and 10 fractional digits.",
                "Follow-up requires medication and lab. Inclusive day bounds require after=true. The default is day one onward.",
            ],
        },
        "responses": {
            "released": {"http": 200, "fields": ["status", "definition", "receipt", "count"]},
            "withheld": {"http": 200, "fields": ["status"]},
            "invalid": {"http": 400, "fields": ["status"]},
            "unavailable": {"http": 503, "fields": ["status"]},
        },
        "vocabulary": {
            "diagnoses": DIAGNOSES,
            "operators": OPERATORS,
            "ingredients": DRUGS,
            "product_ingredients": INGREDIENTS,
            "lab_tests": {
                code: {"name": label, "unit": unit} for code, (label, unit) in LABS.items()
            },
        },
    }


def guide(name):
    path = "docs/" + name + ".md"
    markdown = (ROOT / path).read_text(encoding="utf-8")
    # Use a portable sample output name for the hosted command.
    markdown = markdown.replace('".private/benchmark.json"', '"benchmark-run.json"')
    return {"source": source(path), "format": "markdown", "text": markdown}


def project_info():
    reports = {key: read(path) for key, path in REPORTS.items()}
    run = reports["benchmark"]["attempts"][-1]
    require(run["environment"]["minimum"] == MINIMUM, "Minimum mismatch")
    summary = (
        check_benchmark(run) | check_demonstrations(run) | check_tests() | validate_cases(reports)
    )
    notes = {key: read(path) for key, path in NOTES.items()}
    ids = {item["id"] for item in notes["improvements"]["findings"]}
    require(len(ids) == len(notes["improvements"]["findings"]), "Duplicate finding")
    files = sorted({row["name"].split("::")[0] for row in reports["python"]["results"]})
    return {
        "schema_version": "second-query.info.v1",
        "project": {
            "name": "Second Query",
            "event": "Dumroo Hackathon 2026",
            "problem": "3 · Mini Clinical Data Platform",
            "purpose": "Count distinct patients from four synthetic clinical files. Independently verify who qualified, then check what the next count could reveal in combination with earlier releases.",
            "repository": REPO,
            "branch": "main",
            "information": BASE + "/info.json",
            "overview": BASE + "/",
            "benchmarks": BASE + "/#benchmarks",
            "workbench": {
                view: BASE + "/workbench.html#" + view
                for view in ("study", "sandbox", "lab", "history")
            },
            "video": BASE + "/Second-Query.mp4",
            "proposal": BASE + "/Second-Query.pdf",
            "readme": REPO + "#readme",
            "source_archive": REPO + "/archive/refs/heads/main.zip",
        },
        "summary": summary,
        "study": study_info(run),
        "benchmarks": benchmarks(run),
        "scope": {
            "measurement": "Project measurements on the supplied synthetic folder and isolated exercises. No clinical inference or official score.",
            "separation": "Vercel serves aggregate results, video, proposal and a browser exercise. The Python application imports local CSVs and recomputes counts.",
            "privacy": "The minimum-group safeguard addresses differencing within a single maintained history. Refusals, timing, outside knowledge, a privileged operator or restoration of an old workspace can convey or lose information. No differential privacy or clinical validation claim.",
            "evidence": "Reports retain their own dates and environments. Development attempts, archive checks and repeated suites overlap. Do not sum them as unique tests.",
            "publication": "Public technical information only. No individual records, operational secrets, application documents, private conversations or user sessions.",
        },
        "index": {
            "paths": "File paths resolve against the repository root. Relative links in guides resolve from their source documents. source_files lists smaller, independently retrievable records and SHA-256 digests.",
            "benchmark_samples": "reports.benchmark.attempts[-1].imports[0].api",
            "python_cases": "python_case_index assigns per-invocation IDs and zero-based offsets in reports.python.results. The reporter omits parameter strings. Scenario labels describe parameterized cases in source order. Each result includes stage outcomes and timings.",
            "acceptance": "reports.acceptance.cases links scenarios to tests and supporting artifacts.",
            "browser": "reports.chrome.events and reports.edge.events cover local desktop and phone emulation.",
            "sandbox": "reports.practice_cases.histories[].steps reference reports.practice_cases.questions by key. reports.practice is the original aggregate run.",
            "presentation": "reports.website.production_preview and reports.website.production_transitions record the website checks.",
            "fixes": "development and improvements cover engineering changes and regression evidence.",
            "earlier_work": "reports.validation_history, reports.rehearsal, reports.interval, reports.operator, reports.film and reports.proposal preserve earlier tests and production verification.",
        },
        "source_files": {key: source(path) for key, path in (REPORTS | NOTES).items()},
        "reproduction": {
            "python": "64-bit Python 3.12–3.14 in an isolated virtual environment",
            "recorded_evidence": "python -m tools.verify_evidence",
            "local": [
                "python -m pip install -r requirements.txt",
                'python -m secondquery --data "path/to/coherent-clinical-data-csv"',
            ],
            "full_tests": {
                "requirements": "Point SQ_DATA at the four synthetic CSVs and set SQ_FULL_TEST=1. The browser checks need the local service running and the selected browser installed.",
                "commands": [
                    "python -m pip install -r requirements-dev.txt",
                    "python -m pytest -q",
                    "python -m tools.benchmark --output benchmark-run.json",
                    "python -m tools.verify_practice",
                    "python -m tools.browser_test --channel chrome",
                    "python -m tools.browser_test --channel msedge --report edge-run.json",
                ],
            },
            "website": {
                "requirements": "Python runtime dependencies, Node.js 20.9 or later and npm. Run the verification command in a second terminal with the Python development dependencies and Chrome.",
                "commands": [
                    "npm ci --prefix hosted",
                    "python -m tools.build_preview hosted/public",
                    "npm run build --prefix hosted",
                    "npm start --prefix hosted -- --hostname 127.0.0.1",
                    "python -m tools.verify_preview http://127.0.0.1:3000 preview.json",
                ],
            },
        },
        "architecture": {
            "components": {
                path: {"role": role, "link": REPO + "/blob/main/" + path}
                for path, role in COMPONENTS.items()
            },
            "test_sources": {path: source(path) for path in files},
            "backend_dependencies": (ROOT / "requirements.txt")
            .read_text(encoding="utf-8")
            .splitlines(),
            "web_dependencies": read("hosted/package.json")["dependencies"],
            "automation": "OpenAI Codex supported research, implementation, testing, documentation and packaging. Sound provided the demo narration. No inference service is required for the app.",
        },
        "local_api": api_info(),
        **notes,
        "python_case_index": test_index(reports),
        "reports": reports,
        "guides": {name: guide(name) for name in GUIDES},
    }


def encode_info():
    return (
        json.dumps(project_info(), ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        + "\n"
    ).encode("utf-8")
