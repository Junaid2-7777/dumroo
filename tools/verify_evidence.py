"""Check consistency of the shipped evidence without importing the app or opening any CSV."""

import hashlib
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def report(name):
    return json.loads((ROOT / "reports" / f"{name}.json").read_text(encoding="utf-8"))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def check_hash(relative, digest):
    path = ROOT / relative
    require(path.is_file(), f"Missing {relative}")
    require(hashlib.sha256(path.read_bytes()).hexdigest() == digest, f"Changed {relative}")


def check_benchmark(run):
    require(
        run["status"] == "passed" and run["unchanged_code"] and run["scratch_removed"],
        "Incomplete benchmark",
    )
    hashes = run["environment"]["sha256"]
    files = {p.name: p.relative_to(ROOT) for p in (ROOT / "secondquery").glob("*.py")}
    files.update({name: Path(name) for name in ("requirements.txt", "requirements-dev.txt")})
    files["benchmark.py"] = Path("tools/benchmark.py")
    require(files.keys() == hashes.keys(), "Measured source file list changed")
    for name, path in files.items():
        check_hash(path, hashes[name])

    fresh, renamed, plain = run["imports"]
    rows = fresh["rows"]
    require(set(rows) == {"patients", "conditions", "medications", "observations"}, "Tables")
    require(rows.keys() == run["all_dates"].keys(), "Date coverage")
    for name, counts in rows.items():
        require(all(type(n) is int and n >= 0 for n in counts.values()), f"Counts in {name}")
        total = counts["retained"] + counts["removed"] + counts["rejected"]
        require(counts["input"] == total, f"Row balance in {name}")
        dates = run["all_dates"][name]
        require(
            dates["consistent"] and dates["facts_checked"] == counts["facts"], f"Dates in {name}"
        )

    for item, name in zip((fresh, renamed, plain), ("fresh", "renamed", "unshifted"), strict=True):
        require(item["scenario"] == name and item["shifted"] is (name != "unshifted"), name)
        require(item["rows"] == rows and item["source_sha256"] == fresh["source_sha256"], name)
        ref = item["reference"]
        require(ref["same_members"] and ref["same_index_dates"], f"CSV comparison for {name}")
        if name != "fresh":
            for field in ("receipt", "membership", "history_file", "source", "row_audit"):
                require(item["same_as_fresh"][field] is True, f"{name} replay of {field}")

    for label in ("official", "diagnosis"):
        api = fresh["api"][label]
        require(api["exact_members_matched"] and api["decision"] == "released", label)
        samples = sorted(api["timed_ms"])
        require(len(samples) == run["protocol"]["timed_calls"] > 0, f"{label} sample size")
        require(all(math.isfinite(t) and t >= 0 for t in samples), f"{label} timings")
        require(len(api["warmup_ms"]) == run["protocol"]["warmups"], f"{label} warmups")
        require(api["valid_responses"] == len(samples) + len(api["warmup_ms"]), label)
        for p in (50, 95):
            value = samples[math.ceil(len(samples) * p / 100) - 1]
            require(value == api[f"p{p}_ms"], f"{label} p{p}")
    return {
        "measured_files": len(files),
        "input_rows": sum(row["input"] for row in rows.values()),
        "facts_checked": sum(row["facts"] for row in rows.values()),
        "matching_imports": len(run["imports"]),
        "study_p95_ms": fresh["api"]["official"]["p95_ms"],
    }


def check_demonstrations(run):
    film = report("film")["attempts"][-1]
    pdf = report("proposal")["events"][-1]
    require(film["stage"] == "passed" and film["decoded"] and film["narrated"], "Film")
    require(pdf["passed"] and pdf["pages"] == 1 and pdf["bytes"] < 5_000_000, "Proposal")
    check_hash("deliverables/Second-Query.mp4", film["sha256"])
    check_hash("deliverables/Second-Query.pdf", pdf["sha256"])

    lab, history = report("demo"), report("history-test")
    require(film["lab"] == lab and lab["verified"], "Lab replay")
    require(film["history_test"] == history and history["verified"], "History replay")
    require(history["pairwise"] == [True, True], "Pairwise comparisons")
    require(history["minimum"] == run["environment"]["minimum"] == 10, "Minimum group")
    require(len(lab["faults"]) == 4 and all(f["passed"] for f in lab["faults"]), "Faults")
    require(film["study"] == run["official"], "Study receipt")
    for record, pattern in ((lab, "RWR"), (history, "RRW"), ({"steps": [run["official"]]}, "R")):
        for step, decision in zip(record["steps"], pattern, strict=True):
            if decision == "W":
                require(step == {"status": "withheld"}, "Withheld response")
            else:
                require(step["status"] == "released" and step["count"] >= 10, "Released count")
    return {"qualified": run["official"]["count"], "bad_inputs_rejected": len(lab["faults"])}


def check_tests():
    tests = report("tests")
    require(
        tests["full"] and tests["exit_code"] == tests["failed"] == tests["skipped"] == 0,
        "Incomplete Python suite",
    )
    require(len(tests["results"]) == tests["passed"] == tests["collected"] > 0, "Test count")
    for case in tests["results"]:
        for stage in ("setup", "call", "teardown"):
            require(case["stages"][stage]["outcome"] == "passed", "Python test outcome")
    result = {"python_tests": tests["passed"]}
    for name, channel in (("browser", "chrome"), ("browser-edge", "msedge")):
        checks = report(name)
        require(checks["channel"] == channel and checks["passed"] and checks["events"], channel)
        require(all(event["passed"] for event in checks["events"]), f"{channel} events")
        result[channel] = len(checks["events"])

    exercise = report("practice")["attempts"][-1]
    require(exercise["unchanged_script"] and exercise["passed"], "Practice script")
    check_hash("hosted/practice.js", exercise["script_sha256"])
    for group in exercise["runs"]:
        require(
            group["passed"] and not group["mismatched_steps"] and not group["unexpected_requests"],
            "Practice history",
        )
        require(group["checked"] == sum(group["matched"].values()) > 0, "History count")
    total = sum(group["checked"] for group in exercise["runs"])
    require(total == exercise["checks"] > 0, "Practice total")
    return {**result, "practice_decisions": total}


def main():
    try:
        run = report("benchmark")["attempts"][-1]
        summary = check_benchmark(run) | check_demonstrations(run) | check_tests()
    except (OSError, ValueError, KeyError, IndexError, TypeError, OverflowError) as exc:
        message = str(exc) if type(exc) is ValueError else type(exc).__name__
        print(
            f"Evidence check failed ({message}). Check the original distribution.", file=sys.stderr
        )
        return 1
    print(
        json.dumps(
            {"scope": "Recorded evidence only. No CSVs read or tests rerun.", **summary}, indent=2
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
