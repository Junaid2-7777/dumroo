"""Trusted operator workflow. All researcher results go through the durable ledger."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import tempfile
import threading
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from time import perf_counter

import duckdb

from .fixtures import add_faults, derive
from .ingest import ingest, pseudonym, shift_days
from .ledger import MINIMUM, IntegrityError, Ledger, initialize
from .query import DIAGNOSES, DRUGS, LABS, OFFICIAL, Question, members
from .reference import oracle

ROLES = ("patients", "conditions", "medications", "observations")


def fingerprint(folder: Path) -> str:
    """Bind history to the actual bytes, never a filename supplied by a researcher."""
    digest = hashlib.sha256()
    for role in ROLES:
        with (folder / f"{role}.csv").open("rb") as stream:
            digest.update(hashlib.file_digest(stream, "sha256").digest())
    return digest.hexdigest()


def workspace(root: Path) -> bytes:
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    key = root / "identity.key"
    ledger = root / "history.sqlite"
    if not key.exists() and not any(root.iterdir()):
        with os.fdopen(os.open(key, os.O_EXCL | os.O_CREAT | os.O_WRONLY, 0o600), "wb") as f:
            f.write(secrets.token_bytes(32))
        initialize(ledger, key.read_bytes())
    if not key.is_file() or not ledger.is_file() or key.stat().st_size != 32:
        raise IntegrityError("Incomplete workspace")
    return key.read_bytes()


def compare_reference(con, folder, secret, shift):
    """Compare exact membership and all first dates, never just two totals."""
    selected, starts = oracle(folder)
    expected = {pseudonym(secret, "patient", pid) for pid in selected}
    days = {
        pseudonym(secret, "patient", pid): day
        + timedelta(days=shift_days(secret, pid) if shift else 0)
        for pid, day in starts.items()
    }
    actual = dict(
        con.execute("""
        SELECT pid, min(start_day) FROM medications
        WHERE ingredient='metformin' GROUP BY pid
    """).fetchall()
    )
    return {
        "same_members": expected == members(con, OFFICIAL),
        "same_index_dates": days == actual,
    }


def save_json(output: Path, obj: dict) -> None:
    """Atomic operator report without source records, paths, keys or embedded inputs."""
    output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=output.parent, mode="w", encoding="utf-8", delete=False
    ) as temp:
        json.dump(obj, temp, indent=2, allow_nan=False)
        temp.write("\n")
    os.replace(temp.name, output)


@dataclass
class Study:
    con: duckdb.DuckDBPyConnection
    ledger: Ledger
    checks: dict
    report: dict
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def describe(self):
        return {
            "question": OFFICIAL.model_dump(exclude_none=True),
            "catalog": {
                "diagnoses": [{"code": code, "label": label} for code, label in DIAGNOSES.items()],
                "drugs": DRUGS,
                "labs": [
                    {"code": code, "label": label, "unit": unit}
                    for code, (label, unit) in LABS.items()
                ],
            },
            "checks": self.checks,
            "minimum": MINIMUM,
        }

    def count(self, question: Question) -> dict:
        with self._lock:
            if (
                question.drug
                and self.con.execute(
                    "SELECT 1 FROM uncertain_drugs WHERE ingredient IN (?, '*') LIMIT 1",
                    [question.drug],
                ).fetchone()
            ):
                return {"status": "withheld"}
            return self.ledger.release(members(self.con, question), question.definition())

    def close(self):
        self.con.close()


def prepare(folder: Path, root: Path, *, shift: bool = True) -> Study:
    """Always parse the requested folder. Publish only a fully checked clinical store."""
    t0 = perf_counter()
    fingerprint_before = fingerprint(folder)
    secret = workspace(root)
    history = root / "history.sqlite"
    final = root / (fingerprint_before + ".duckdb")
    t1 = perf_counter()
    with tempfile.TemporaryDirectory(dir=root) as work:
        staged = Path(work) / "candidate.duckdb"
        con = duckdb.connect(str(staged))
        try:
            con.execute("SET threads=4")
            con.execute("SET memory_limit='2GB'")
            con.execute("SET enable_progress_bar=false")
            report = ingest(con, folder, secret, shift)
            t2 = perf_counter()
            if not report["balanced"]:
                raise IntegrityError("Unbalanced records")
            comparison = compare_reference(con, folder, secret, shift)
            if not all(comparison.values()):
                raise IntegrityError("Independent reference mismatch")
            population = {r[0] for r in con.execute("SELECT pid FROM patients").fetchall()}
            t3 = perf_counter()
            if fingerprint(folder) != fingerprint_before:
                raise IntegrityError("Source changed during import")
            ledger = Ledger(history, secret, fingerprint_before, population)
            con.execute("CHECKPOINT")
        finally:
            con.close()
        os.replace(staged, final)
    report["reference"] = comparison
    report["input_sha256"] = fingerprint_before
    report["shifted"] = shift
    report["store_bytes"] = final.stat().st_size
    report["seconds"] = dict(
        zip(
            ["preflight", "ingest", "reference", "finalize", "total"],
            [
                round(t, 6)
                for t in (t1 - t0, t2 - t1, t3 - t2, perf_counter() - t3, perf_counter() - t0)
            ],
            strict=True,
        )
    )
    save_json(root / "audit.json", report)
    con = duckdb.connect(str(final), read_only=True, config={"threads": 4})
    return Study(con, ledger, {"balanced": True, "shifted": shift, "reference": True}, report)


def demonstration(source: Path) -> dict:
    """Evaluate all demonstration requests against a disposable, source-derived study.

    No request parameter can select a dataset, reset the real ledger or change
    these tests. Returned numbers pass through precisely the same release rule.
    """
    from pydantic import ValidationError

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        folder = derive(source, root / "fixture")
        add_faults(folder)
        case = prepare(folder, root / "workspace")
        try:
            questions = [
                Question(**{**OFFICIAL.model_dump(), "threshold": t}) for t in ("5.7", "6", "7")
            ]
            steps = [case.count(q) for q in questions]
            file = case.report["files"]["observations"]
            rules = file["rules"]
            invalid = True
            with suppress(ValidationError):
                Question.model_validate({"patient": "forbidden"})
                invalid = False
            faults = [
                {
                    "label": "Wrong lab unit",
                    "passed": bool(rules.get("wrong_unit")),
                    "detail": "A result in mg/dL was rejected because HbA1c requires percent.",
                },
                {
                    "label": "Impossible date",
                    "passed": bool(rules.get("invalid_date")),
                    "detail": "31 April was rejected before comparing calendar days.",
                },
                {
                    "label": "Unknown patient",
                    "passed": bool(rules.get("unknown_patient")),
                    "detail": "An observation without a matching patient was rejected.",
                },
                {
                    "label": "Identifying request",
                    "passed": invalid,
                    "detail": "The query language refused a patient identifier.",
                },
            ]
            return {
                "steps": steps,
                "faults": faults,
                "verified": all(f["passed"] for f in faults)
                and file["rejected"] == 3
                and [s.get("count") for s in steps] == [20, None, 10]
                and [s["status"] for s in steps] == ["released", "withheld", "released"],
            }
        finally:
            case.close()
