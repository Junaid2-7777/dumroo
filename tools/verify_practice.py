"""Compare the browser-only practice decisions to isolated local Study.count runs.

Run python -m tools.verify_practice from the project root. No website is contacted.
Only supported practice selectors enter the parity comparison. No source, derived
records or clinical store enter the browser. Reports contain test statistics only.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import random
import re
import tempfile
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from time import perf_counter

from playwright.sync_api import sync_playwright
from pydantic import ValidationError

from secondquery.fixtures import derive
from secondquery.ledger import MINIMUM
from secondquery.query import OFFICIAL, OPERATORS, Question
from secondquery.study import prepare, save_json

SOURCE = Path(os.environ.get("SQ_DATA", ".private/input/coherent-clinical-data-csv"))
SCRIPT = Path("hosted/practice.js")
REPORT = Path(".private/practice-test.json")
ORIGIN = "https://example.invalid/"
SEED = 28122026
PRESET = OFFICIAL.model_dump(exclude_none=True)
LAB = {"lab": "4548-4", "op": "gt", "threshold": "5.7", "unit": "%"}


def fixture(target: Path) -> Path:
    """Vary only generated templates. derive supplies the measurement distribution."""
    folder = derive(SOURCE, target, size=40)
    for role in ("medications", "patients", "conditions", "observations"):
        path = folder / f"{role}.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            rows = list(reader)
        names = {name.strip().upper(): name for name in rows[0]}
        if role == "medications":
            start = date.fromisoformat(rows[0][names["START"]][:10])
        for i, row in enumerate(rows):
            if role == "observations":
                day = start + timedelta(days=30 if i % 2 == 0 else 120)
                row[names["DATE"]] = f"{day}T10:00:00Z"
            elif i >= 30:
                if role == "patients":
                    row[names["BIRTHDATE"]] = start.replace(year=start.year - 17).isoformat()
                else:
                    code, term = (
                        ("243670", "Aspirin")
                        if role == "medications"
                        else ("15777000", "Prediabetes")
                    )
                    row[names["CODE"]] = code
                    if "DESCRIPTION" in names:
                        row[names["DESCRIPTION"]] = term
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
    return folder


def sequences():
    near = dict(PRESET, threshold="6")
    wider = dict(PRESET, threshold="7")
    window = dict(PRESET, min_days=30, max_days=90)
    yield "threshold_first", [PRESET, near, wider, window, PRESET, near, wider]
    yield "interval_first", [PRESET, window, wider, near, window, PRESET]
    selectors = [{"diagnosis": dx} for dx in ("44054006", "15777000")] + [
        {"drug": drug, "diagnosis": dx}
        for dx in ("44054006", "15777000")
        for drug in ("metformin", "aspirin")
    ]
    for drug in ("aspirin", "metformin"):
        selectors.append({"drug": drug})
        selectors.extend({"drug": drug, "min_age": age} for age in (0, 17, 18, 35, 36, 130))
        selectors.append(dict(LAB, drug=drug, threshold="5", after=True))
    intervals = [
        dict(PRESET, min_days=lo, max_days=hi)
        for lo, hi in (
            (1, 29),
            (1, 30),
            (30, 30),
            (30, 90),
            (30, 119),
            (31, 119),
            (31, 120),
            (120, 120),
            (121, 36500),
            (1, 36500),
        )
    ] + [dict(PRESET, min_days=120), dict(PRESET, max_days=30)]
    comparisons = [
        dict(LAB, op=op, threshold=value)
        for op in OPERATORS
        for value in (
            "-99999999999999.9999999999",
            "0",
            "5.5",
            "5.7",
            "5.8",
            "6.5",
            "7.9999999999",
            "8",
            "8.0000000001",
            "99999999999999.9999999999",
        )
    ]
    invalid = [
        {},
        dict(PRESET, patient="forbidden"),
        dict(LAB, unit="mg/dL"),
        dict(LAB, threshold="5.70000000001"),
        dict(LAB, op="ne"),
        dict(PRESET, min_age=-1),
        dict(PRESET, min_age=131),
        dict(PRESET, min_days=0),
        dict(PRESET, max_days=36501),
        dict(PRESET, min_days=91, max_days=90),
        dict(LAB, after=True),
        dict(LAB, min_days=30),
        {"diagnosis": "44054006", "min_age": 18},
    ]
    yield "selector_boundaries", [PRESET, *selectors]
    yield "calendar_boundaries", [PRESET, *intervals]
    yield "decimal_boundaries", [PRESET, *comparisons]
    yield "invalid_controls", [PRESET, *invalid, window, wider]
    rng = random.Random(SEED)
    for repeat in range(5):
        shuffled = selectors + intervals + comparisons + invalid + [near, wider]
        rng.shuffle(shuffled)
        yield f"seeded_order_{repeat + 1}", [PRESET, *shuffled, PRESET]


def compare(browser, script: str, study, questions: list[dict], run: dict):
    """Compare one fresh pair of histories. Fail closed on malformed refusals."""
    with browser.new_context(offline=True, service_workers="block") as context:

        def intercept(route):
            if route.request.url == ORIGIN and route.request.resource_type == "document":
                route.fulfill(content_type="text/html", body="<!doctype html><title>Local</title>")
            else:
                run["unexpected_requests"] += 1
                route.abort()

        context.route("**/*", intercept)
        page = context.new_page()
        page.goto(ORIGIN)
        page.add_script_tag(content=script)
        if not page.evaluate("isSecureContext && typeof practiceRequest === 'function'"):
            raise RuntimeError("Practice unavailable")
        config = page.evaluate("practiceRequest('/api/study')")
        if (
            config["question"] != PRESET
            or config["minimum"] != MINIMUM
            or config["checks"] != {"balanced": True, "reference": True, "shifted": False}
        ):
            raise ValueError("Wrong practice settings")
        for number, body in enumerate(questions, 1):
            try:
                question = Question.model_validate(body)
            except ValidationError:
                expected = {"status": "invalid"}
            else:
                expected = study.count(question)
            actual = page.evaluate("body => practiceRequest('/api/count', body)", body)
            status = expected["status"]
            matches = actual == expected
            if status == "released":
                matches = (
                    isinstance(actual, dict)
                    and set(actual) == set(expected)
                    and actual.get("status") == "released"
                    and type(actual.get("count")) is int
                    and actual["count"] == expected["count"] >= MINIMUM
                    and actual["definition"] == "Practice cohort · " + expected["definition"]
                    and bool(re.fullmatch(r"SQ-[A-F0-9]{8}", actual["receipt"]))
                    and actual["receipt"] != expected["receipt"]
                )
            if not matches:
                run["mismatched_steps"].append(number)
            else:
                run["matched"][status] += 1
                # Record only matched exercise questions and public decisions.
                # No oracle rows, membership, or count for a refused question.
                case = {"step": number, "question": body, "decision": status, "matched": True}
                if status == "released":
                    case["count"] = actual["count"]
                run["cases"].append(case)
            run["checked"] += 1


def main() -> int:
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    log = json.loads(REPORT.read_text(encoding="utf-8")) if REPORT.exists() else {"attempts": []}
    attempt = {
        "started": datetime.now(UTC).isoformat(),
        "command": "python -m tools.verify_practice",
        "scope": "Local JS decisions versus validated Python Study.count on derived templates. "
        "Compare exact released counts and definitions, require distinct practice receipts "
        "and generic refusals. The published aggregate is outside this test.",
        "seed": SEED,
        "runs": [],
        "passed": False,
    }
    log["attempts"].append(attempt)
    started = perf_counter()
    try:
        raw = SCRIPT.read_bytes()
        attempt["script_sha256"] = hashlib.sha256(raw).hexdigest()
        with (
            tempfile.TemporaryDirectory(dir=".private") as temp,
            sync_playwright() as driver,
            driver.chromium.launch(channel="chrome") as browser,
        ):
            attempt["chrome"] = browser.version
            source = fixture(Path(temp) / "derived")
            for name, questions in sequences():
                run = {
                    "name": name,
                    "checked": 0,
                    "matched": {"released": 0, "withheld": 0, "invalid": 0},
                    "mismatched_steps": [],
                    "unexpected_requests": 0,
                    "cases": [],
                }
                attempt["runs"].append(run)
                with closing(prepare(source, Path(temp) / name)) as study:
                    compare(browser, raw.decode("utf-8"), study, questions, run)
                run["passed"] = not run["mismatched_steps"] and not run["unexpected_requests"]
        attempt["unchanged_script"] = SCRIPT.read_bytes() == raw
        attempt["passed"] = attempt["unchanged_script"] and all(
            r["passed"] for r in attempt["runs"]
        )
    except Exception as error:
        attempt["error_type"] = type(error).__name__
    finally:
        attempt["checks"] = sum(r["checked"] for r in attempt["runs"])
        attempt["elapsed_seconds"] = round(perf_counter() - started, 3)
        attempt["completed"] = datetime.now(UTC).isoformat()
        save_json(REPORT, log)
    print(json.dumps({k: attempt[k] for k in ("passed", "checks", "elapsed_seconds")}))
    return 0 if attempt["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
