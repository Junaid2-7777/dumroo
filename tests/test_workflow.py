"""PYTEST_DONT_REWRITE
Exercise CLI and snapshot boundaries without recording private exception data.
"""

import csv
import json
import shutil
import subprocess
import sys
from contextlib import closing
from uuid import uuid4

import pytest

from secondquery import study
from secondquery.ledger import IntegrityError
from secondquery.query import OFFICIAL, Question, members
from secondquery.study import prepare


def test_i01_p01_p07_rename_restart_and_key_loss(sample, tmp_path):
    state = tmp_path / "state"
    with closing(prepare(sample, state)) as first:
        prior = members(first.con, OFFICIAL)
        result = first.count(OFFICIAL)
        assert result["count"] == 20
    renamed = sample.rename(tmp_path / "renamed source folder")
    with closing(prepare(renamed, state, shift=False)) as second:
        assert second.count(OFFICIAL) == result
        assert members(second.con, OFFICIAL) == prior
        follow = Question(**{**OFFICIAL.model_dump(), "threshold": "6"})
        assert second.count(follow) == {"status": "withheld"}
    (state / "identity.key").unlink()
    with pytest.raises(IntegrityError):
        prepare(renamed, state)


def test_i02_replacement_population(sample, tmp_path):
    state = tmp_path / "state"
    with closing(prepare(sample, state)) as one:
        assert one.count(OFFICIAL)["count"] == 20
        prior = members(one.con, OFFICIAL)
    replacement = shutil.copytree(sample, tmp_path / "different")
    ids = {}
    for role in ("patients", "medications", "observations", "conditions"):
        path = replacement / f"{role}.csv"
        key = "Id" if role == "patients" else "PATIENT"
        with path.open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        for i, row in enumerate(rows):
            row[key] = ids.setdefault(row[key], str(uuid4()))
            if role == "observations" and i < 10:
                row["VALUE"] = "5.7"
        with path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(reversed(rows[:-1]))
    with closing(prepare(replacement, state)) as two:
        assert two.count(OFFICIAL)["count"] == 10
        assert all(two.report["reference"].values())
        assert prior.isdisjoint(members(two.con, OFFICIAL))
    # Same people, different bytes. Reusing a state directory must fail closed.
    path = replacement / "conditions.csv"
    path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
    with pytest.raises(IntegrityError):
        prepare(replacement, state)


def test_moving_source_and_reference_mismatch(sample, tmp_path, monkeypatch):
    state = tmp_path / "state"
    actual = study.fingerprint(sample)
    with monkeypatch.context() as patch:
        values = iter([actual, "changed"])
        patch.setattr(study, "fingerprint", lambda _: next(values))
        with pytest.raises(IntegrityError, match="changed"):
            prepare(sample, state)
    monkeypatch.setattr(study, "oracle", lambda _: (set(), {}))
    with pytest.raises(IntegrityError, match="reference"):
        prepare(sample, state)
    assert not list(state.glob("*.duckdb"))


def test_i03_cli_sanitized_stale_result(sample, tmp_path):
    state = tmp_path / "state"
    command = [
        sys.executable,
        "-m",
        "secondquery",
        "--data",
        str(sample),
        "--state",
        str(state),
        "--no-serve",
        "--demo",
    ]
    ok = subprocess.run(command, capture_output=True, check=True)
    assert json.loads(ok.stdout)["lab"]["verified"]
    (sample / "conditions.csv").write_text("private-marker\n", encoding="utf-8")
    error = subprocess.run(command, capture_output=True, check=False)
    assert error.returncode != 0 and not error.stderr
    assert "private-marker" not in error.stdout.decode()
    assert json.loads(error.stdout)["status"] == "unavailable"
    for name in ("receipt.json", "audit.json"):
        assert json.loads((state / name).read_text()) == {"status": "unavailable"}
