"""Offline operator measurements. Use only with the supplied synthetic study.

Run from the repository root with python -m tools.benchmark --data <input>.
Only the official receipt and summary statistics leave the temporary study.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import platform
import shutil
import sys
import tempfile
import threading
from contextlib import closing, contextmanager
from datetime import UTC, date, datetime, timedelta
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

import duckdb
import psutil
from fastapi.testclient import TestClient

from secondquery.api import create_app
from secondquery.fixtures import derive
from secondquery.ingest import pseudonym
from secondquery.ledger import MINIMUM, POLICY
from secondquery.query import OFFICIAL, Question, members
from secondquery.reference import _birthdays, _diabetes
from secondquery.study import ROLES, prepare, save_json

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "secondquery-benchmark-v1"
WARMUP, CALLS = 5, 50
ORDERS = {
    "thresholds_first": ("official", "above_6", "above_7", "above_8", "within_90_days"),
    "time_first": ("official", "within_90_days", "above_6", "above_7", "above_8"),
}


class BenchmarkError(RuntimeError):
    """A check failed. These labels are fixed strings safe for the report."""


def check(condition, label):
    if not condition:
        raise BenchmarkError(label)


def stamp():
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def revisions():
    files = [Path(__file__), ROOT / "requirements-dev.txt", ROOT / "requirements.txt"]
    files.extend(sorted((ROOT / "secondquery").glob("*.py")))
    return {p.name: sha(p) for p in files}


def provenance():
    cpu = platform.processor() or platform.machine()
    if sys.platform == "win32":
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
        ) as key:
            cpu = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
    packages = "duckdb numpy pandas psutil fastapi pydantic starlette httpx anyio"
    return {
        "python": platform.python_version(),
        "virtualenv": sys.prefix != sys.base_prefix,
        "packages": {name: version(name) for name in packages.split()},
        "os": [platform.system(), platform.release(), platform.version(), platform.machine()],
        "cpu": cpu,
        "cores": psutil.cpu_count(logical=False),
        "logical_processors": psutil.cpu_count(),
        "ram_bytes": psutil.virtual_memory().total,
        "policy": POLICY,
        "minimum": MINIMUM,
        "sha256": revisions(),
        "paid_services": 0,
    }


def peak_rss():
    if sys.platform == "win32":
        return psutil.Process().memory_info().peak_wset
    import resource

    maximum = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return maximum if sys.platform == "darwin" else maximum * 1024


def disk_bytes(root):
    total = 0
    for file in root.rglob("*"):
        try:
            if file.is_file():
                total += file.stat().st_size
        except FileNotFoundError:
            continue  # A transient file closed between listing and stat.
    return total


@contextmanager
def monitor(state, record):
    """Sample only this process and the working files, including import staging."""
    process = psutil.Process()
    stop = threading.Event()
    record.update(interval_ms=50, samples=0, sampled_rss_bytes=0, sampled_disk_bytes=0)

    def sample():
        while True:
            record["sampled_rss_bytes"] = max(
                record["sampled_rss_bytes"], process.memory_info().rss
            )
            record["sampled_disk_bytes"] = max(record["sampled_disk_bytes"], disk_bytes(state))
            record["samples"] += 1
            if stop.wait(record["interval_ms"] / 1000):
                break

    worker = threading.Thread(target=sample)
    worker.start()
    try:
        yield
    finally:
        active = worker.is_alive()
        stop.set()
        worker.join()
        check(active and record["samples"] > 0, "resource_monitor")
        record["final_disk_bytes"] = disk_bytes(state)


def audited_rows(study):
    """Recount materialized audit outcomes and verify gap-free logical ordinals."""
    data = study.con.execute("""
        SELECT source, count(*), count(DISTINCT source_row), min(source_row), max(source_row),
               count(*) FILTER (WHERE disposition='retained'),
               count(*) FILTER (WHERE disposition='removed'),
               count(*) FILTER (WHERE disposition='rejected')
        FROM audit GROUP BY source
    """).fetchall()
    fields = ("input", "retained", "removed", "rejected", "facts")
    result = {}
    for role, total, distinct, first, last, kept, removed, rejected in data:
        check(role in ROLES and total == distinct == last and first == 1, "source_row")
        check(total == kept + removed + rejected, "row_balance")
        audit = study.report["files"][role]
        facts = study.con.execute(f"SELECT count(*) FROM {role}").fetchone()[0]
        if role == "medications":
            unique = study.con.execute(
                "SELECT count(DISTINCT (source_row, ingredient)) FROM medications"
            ).fetchone()[0]
            check(facts == unique and facts >= kept, "ingredient_lineage")
        else:
            check(facts == kept, "fact_lineage")
        counts = (total, kept, removed, rejected, facts)
        check(counts == tuple(audit[k] for k in fields), "audit_consistency")
        errors = study.con.execute(
            f"""
            WITH a AS (SELECT * FROM audit WHERE source=?),
            f AS (SELECT DISTINCT source_row FROM {role})
            SELECT count(*) FROM a FULL JOIN f USING (source_row)
            LEFT JOIN a original ON a.representative=original.source_row
            WHERE a.source_row IS NULL OR a.reasons IS NULL
               OR (a.disposition='retained') <> (f.source_row IS NOT NULL)
               OR (a.disposition='retained' AND
                    (len(a.reasons)<>0 OR a.representative IS DISTINCT FROM a.source_row))
               OR (a.disposition='rejected' AND len(a.reasons)=0)
               OR (a.disposition='removed' AND
                    (a.reasons<>['exact_duplicate'] OR a.representative>=a.source_row
                     OR original.disposition IS DISTINCT FROM 'retained'))
        """,
            [role],
        ).fetchone()[0]
        check(errors == 0, "audit_lineage")
        result[role] = dict(zip(fields, counts, strict=True))
    check(set(result) == set(ROLES), "missing_role")
    return {role: result[role] for role in ROLES}


def compare_all_dates(original, shifted):
    """Compare full stores by logical fact. No dates or references leave this check."""
    columns = {
        "patients": (("birth", "death"), ("name_ref", "address_ref")),
        "conditions": (("start_day", "stop_day"), ("code", "encounter_ref")),
        "medications": (
            ("start_day", "stop_day"),
            ("code", "age_years", "payer_ref", "encounter_ref"),
        ),
        "observations": (("day",), ("code", "value_num", "unit", "encounter_ref", "category_ref")),
    }
    verified = {}
    with duckdb.connect(config={"threads": 4, "memory_limit": "2GB"}) as db:
        db.execute("SET max_temp_directory_size='0B'")
        for alias, path in (("plain", original), ("displaced", shifted)):
            # ATTACH requires a literal. Both filenames are private scratch files.
            literal = str(path.resolve()).replace("'", "''")
            db.execute(f"ATTACH '{literal}' AS {alias} (READ_ONLY)")
        db.execute("""
            CREATE TEMP TABLE offsets AS
            SELECT pid, (s.birth - p.birth)::INTEGER AS delta
            FROM plain.patients p JOIN displaced.patients s USING(pid,source_row)
        """)
        for role, (dates, unchanged) in columns.items():
            keys = "source_row, pid" + (", ingredient" if role == "medications" else "")
            mismatch = [f"s.{key} IS DISTINCT FROM p.{key} + delta" for key in dates]
            mismatch += [f"s.{key} IS DISTINCT FROM p.{key}" for key in unchanged]
            count, bad = db.execute(f"""
                SELECT count(*), count(*) FILTER (WHERE
                    p.pid IS NULL OR s.pid IS NULL OR delta IS NULL
                    OR abs(delta) NOT BETWEEN 1 AND 182 OR {" OR ".join(mismatch)})
                FROM plain.{role} p FULL JOIN displaced.{role} s USING ({keys})
                LEFT JOIN offsets USING(pid)
            """).fetchone()
            check(count > 0 and bad == 0, f"{role}_shift")
            verified[role] = {"facts_checked": count, "date_columns": dates, "consistent": True}
    return verified


def latency(study, source, released):
    """Use the real ASGI stack, SQLite ledger and DuckDB. No external socket."""
    measurements = {}
    questions = {"official": OFFICIAL, "diagnosis": Question(diagnosis=OFFICIAL.diagnosis)}
    expected = {
        pseudonym(study.ledger.secret, "patient", pid)
        for pid in _diabetes(source).intersection(_birthdays(source))
    }
    check(members(study.con, questions["diagnosis"]) == expected, "diagnosis_members")
    with TestClient(create_app(study, source), base_url="http://127.0.0.1") as client:
        for label, question in questions.items():
            payload = question.model_dump(exclude_none=True)
            samples = []
            for _ in range(WARMUP + CALLS):
                start = perf_counter()
                response = client.post("/api/count", json=payload)
                body = response.json()
                samples.append(round((perf_counter() - start) * 1000, 4))
                check(response.status_code == 200, "api_status")
                check(response.headers["cache-control"] == "no-store", "no_store")
                if label == "official":
                    check(body == released, "receipt_replay")
                else:
                    check(
                        body == {"status": "withheld"}
                        or (
                            body.get("status") == "released"
                            and body.get("count") == len(expected)
                            and len(expected) >= MINIMUM
                            and body.get("definition") == question.definition()
                        ),
                        "diagnosis_status",
                    )
                    if len(samples) == 1:
                        first = body
                    check(body == first, "diagnosis_repeat")
            timed = samples[WARMUP:]
            ranked = sorted(timed)
            measurements[label] = {
                "exact_members_matched": True,
                "decision": body["status"],
                "warmup_ms": samples[:WARMUP],
                "timed_ms": timed,
                "p50_ms": ranked[math.ceil(CALLS * 0.5) - 1],
                "p95_ms": ranked[math.ceil(CALLS * 0.95) - 1],
                "valid_responses": len(samples),
            }
    return measurements


def renamed_files(source: Path, renamed: Path):
    renamed.mkdir()
    methods = {}
    for role in ROLES:
        src, dest = source / f"{role}.csv", renamed / f"{role}.csv"
        try:
            dest.hardlink_to(src)
            methods[role] = "hardlink"
        except OSError:
            shutil.copyfile(src, dest)
            methods[role] = "copy"
    return methods


def measure_import(folder, state, record):
    started = perf_counter()
    with closing(prepare(folder, state, shift=record["shifted"])) as study:
        record["prepare_s"] = round(perf_counter() - started, 6)
        report = study.report
        record.update(
            phases_s=report["seconds"],
            by_file_s={role: report["files"][role]["seconds"] for role in ROLES},
            reference=report["reference"],
            source_sha256=report["input_sha256"],
            store_bytes=report["store_bytes"],
            threads=study.con.execute("SELECT current_setting('threads')").fetchone()[0],
        )
        check(report["balanced"] and all(report["reference"].values()), "comparison")
        started = perf_counter()
        answer = study.count(OFFICIAL)
        record["first_count_ms"] = round((perf_counter() - started) * 1000, 4)
        check(answer["status"] == "released" and answer["count"] >= MINIMUM, "official_release")
        record["rows"] = audited_rows(study)
        if record["scenario"] == "fresh":
            record["api"] = latency(study, folder, answer)
        return answer, members(study.con, OFFICIAL), sha(state / "history.sqlite")


def utility_fixture(source, target):
    """Vary later lab values and dates in a fixed, source-derived test population."""
    folder = derive(source, target, size=80)
    path = folder / "observations.csv"
    with path.open(encoding="utf-8", newline="") as f:
        labs = list(csv.DictReader(f))
    columns = {name.strip().upper(): name for name in labs[0]}
    value, when = columns["VALUE"], columns["DATE"]
    for i, row in enumerate(labs):
        row[value] = ("9", "7.5", "6.5", "5.8")[i // 10] if i < 40 else "5.5"
        start = date.fromisoformat(row[when][:10]) - timedelta(days=1)
        day = start + timedelta(days=30 if i % 2 == 0 else 120)
        row[when] = f"{day}T10:00:00Z"
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=labs[0].keys())
        writer.writeheader()
        writer.writerows(labs)
    return folder


def utility(source, root, order):
    """Only question totals may leave this deliberately isolated experiment."""
    questions = {
        "official": OFFICIAL,
        "within_90_days": OFFICIAL.model_copy(update={"max_days": 90}),
    }
    for t in ("6", "7", "8"):
        questions[f"above_{t}"] = OFFICIAL.model_copy(update={"threshold": t})
    fixture = utility_fixture(source, root / "fixture")
    baseline = permitted = 0
    with closing(prepare(fixture, root / "state")) as study:
        for name in order:
            question = questions[name]
            passes = len(members(study.con, question)) >= MINIMUM
            response = study.count(question)
            released = response["status"] == "released"
            check(not released or passes, "minimum_floor")
            check(released or response == {"status": "withheld"}, "uniform_refusal")
            baseline += passes
            permitted += released
    return {
        "order": order,
        "questions": len(order),
        "threshold_only": baseline,
        "history_aware": permitted,
        "extra_withheld": baseline - permitted,
        "retained_fraction": permitted / baseline if baseline else None,
    }


def benchmark(source, scratch, result, checkpoint):
    state = scratch / "state"
    renamed = scratch / "same files with spaces"
    result["environment"] = provenance()
    result["input_bytes"] = sum((source / f"{role}.csv").stat().st_size for role in ROLES)
    result["imports"] = []
    baseline = None
    shifted_copy = scratch / "displaced.duckdb"
    for label, folder, shift in (
        ("fresh", source, True),
        ("renamed", renamed, True),
        ("unshifted", source, False),
    ):
        result["stage"] = label
        if label == "renamed":
            result["renamed_method"] = renamed_files(source, renamed)
        record = {"scenario": label, "shifted": shift, "resources": {}}
        result["imports"].append(record)
        checkpoint()
        with monitor(state, record["resources"]):
            evidence = measure_import(folder, state, record)
        if baseline is None:
            baseline = evidence
            result["official"] = evidence[0]
        else:
            first = result["imports"][0]
            record["same_as_fresh"] = {
                "receipt": evidence[0] == baseline[0],
                "membership": evidence[1] == baseline[1],
                "history_file": evidence[2] == baseline[2],
                "source": record["source_sha256"] == first["source_sha256"],
                "row_audit": record["rows"] == first["rows"],
            }
            check(all(record["same_as_fresh"].values()), "replay")
        if label == "renamed":
            shutil.copyfile(state / (record["source_sha256"] + ".duckdb"), shifted_copy)
        if label == "unshifted":
            result["stage"] = "date_validation"
            result["all_dates"] = compare_all_dates(
                state / (record["source_sha256"] + ".duckdb"), shifted_copy
            )
        checkpoint()
    result["utility"] = {}
    for name, order in ORDERS.items():
        result["stage"] = name
        result["utility"][name] = utility(source, scratch / name, order)
        checkpoint()
    before, after = result["environment"]["sha256"], revisions()
    result["unchanged_code"] = before == after
    if before != after:
        result["changed_files"] = sorted(
            k for k in before.keys() | after if before.get(k) != after.get(k)
        )
        raise BenchmarkError("code_changed")
    result["stage"] = "cleanup"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data", type=Path, default=os.getenv("SQ_DATA"), required=not os.getenv("SQ_DATA")
    )
    parser.add_argument("--output", type=Path, default=Path(".private/benchmark.json"))
    args = parser.parse_args()
    output = args.output
    if output.exists():
        log = json.loads(output.read_text(encoding="utf-8"))
        if log.get("schema") != SCHEMA:
            parser.error("Choose a new benchmark report destination.")
    else:
        log = {"schema": SCHEMA, "attempts": []}
    result = {
        "started_utc": stamp(),
        "stage": "setup",
        "status": "running",
        "command": "python -m tools.benchmark --data <input> --output <report>",
        "protocol": {
            "api": "FastAPI TestClient, serial POST /api/count, nearest rank",
            "warmups": WARMUP,
            "timed_calls": CALLS,
            "orders": ORDERS,
            "key": "fresh random key, retained across three imports",
        },
    }
    log["attempts"].append(result)

    def checkpoint():
        save_json(output, log)

    checkpoint()
    start = perf_counter()
    try:
        with tempfile.TemporaryDirectory() as work:
            benchmark(args.data, Path(work), result, checkpoint)
        result["scratch_removed"] = not Path(work).exists()
        check(result["scratch_removed"], "cleanup")
        result.update(status="passed", stage="complete")
    except Exception as exc:
        result.update(status="failed", error=type(exc).__name__)
        if isinstance(exc, BenchmarkError):
            result["check"] = str(exc)
    finally:
        result["elapsed_s"] = round(perf_counter() - start, 6)
        result["process_peak_rss_bytes"] = peak_rss()
        result["ended_utc"] = stamp()
        checkpoint()
    print(json.dumps({key: result[key] for key in ("stage", "status", "elapsed_s")}))
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
