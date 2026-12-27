"""Verify the actual operator command, transaction boundary and private report."""

from __future__ import annotations

import json
import os
import socket
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from secondquery.api import create_app
from secondquery.audit import operator_report
from secondquery.catalog import LABS, UNITS
from secondquery.query import OFFICIAL, Question
from secondquery.runtime import operator_lease
from secondquery.study import prepare, save_json, save_text


def invoke(sample, state, *flags):
    return subprocess.run(
        [sys.executable, "-m", "secondquery", "--data", str(sample), "--state", str(state), *flags],
        capture_output=True,
        timeout=40,
        check=False,
    )


def test_cli_audit_and_failure_invalidation(sample, tmp_path):
    state = tmp_path / "state"
    result = invoke(sample, state, "--no-serve", "--demo")
    assert result.returncode == 0 and not result.stderr
    report = state / "audit.html"
    html = report.read_text(encoding="utf-8")
    assert "160 source rows reconciled" in html
    assert "Input" in html and "Rejected" in html and "First metformin" not in html
    assert "http" not in html.replace("http-equiv", "") and "<script" not in html
    receipt = json.loads(result.stdout)
    assert receipt["lab"]["verified"] and receipt["history_test"]["verified"]
    assert receipt["history_test"]["steps"][-1] == {"status": "withheld"}
    (sample / "patients.csv").unlink()
    failed = invoke(sample, state, "--no-serve")
    assert failed.returncode != 0 and not failed.stderr
    assert "patients.csv" in json.loads(failed.stdout)["check"]
    assert str(tmp_path) not in failed.stdout.decode()
    assert "source rows" not in report.read_text()


def test_workspace_busy_does_not_destroy_an_active_receipt(sample, tmp_path):
    state = tmp_path / "state"
    with closing(prepare(sample, state)) as study:
        prior = study.count(OFFICIAL)
        save_json(state / "receipt.json", prior)
    with operator_lease(state):
        busy = invoke(sample, state, "--no-serve")
        assert busy.returncode != 0 and "workspace" in json.loads(busy.stdout)["check"]
        assert json.loads((state / "receipt.json").read_text()) == prior
    with operator_lease(state):
        pass


def test_port_in_use_exits_before_import(sample, tmp_path):
    state = tmp_path / "state"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        failed = invoke(sample, state, "--port", str(sock.getsockname()[1]))
        assert failed.returncode != 0 and "port" in json.loads(failed.stdout)["check"]
        assert not state.exists()


def test_failed_publication_does_not_reserve_a_study(sample, tmp_path, monkeypatch):
    state = tmp_path / "state"
    real = os.replace

    def fail_only_publication(src, dest):
        if Path(dest).suffix == ".duckdb":
            raise PermissionError("simulation")
        return real(src, dest)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", fail_only_publication)
        with pytest.raises(PermissionError):
            prepare(sample, state)
    with closing(sqlite3.connect(state / "history.sqlite")) as db:
        assert db.execute("SELECT count(*) FROM history").fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM people").fetchone() == (0,)
    assert not list(state.glob("*.duckdb"))
    with closing(prepare(sample, state)) as study:
        assert study.count(OFFICIAL)["status"] == "released"


def test_no_temp_report_left_on_io_error(tmp_path, monkeypatch):
    path = tmp_path / "audit.html"
    save_text(path, "existing")

    def fail(src, dst):
        raise OSError("write failed")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError):
        save_text(path, "new")
    assert list(tmp_path.iterdir()) == [path]
    assert path.read_text() == "existing"


def test_report_rejects_corruption_and_stays_private(sample, tmp_path):
    with closing(prepare(sample, tmp_path / "state")) as study:
        with TestClient(create_app(study, sample), base_url="http://localhost") as client:
            for path in (
                "/audit.html",
                "/api/audit.html",
                "/static/audit.html",
                "/state/audit.html",
            ):
                assert client.get(path).status_code == 404
            response = client.post(
                "/api/count",
                content=b'{"threshold":1e9999999999999999999999999}',
                headers={"content-type": "application/json"},
            )
            assert response.status_code == 400
        report = study.report
        report["files"]["patients"]["rules"]["<bad>"] = 1
        html = operator_report(report)
        assert "<bad>" not in html and "input_sha256" not in html
        report["files"]["patients"]["input"] += 1
        with pytest.raises(ValueError):
            operator_report(report)


def test_all_numeric_loinc_labels_and_receipts_are_distinguishable():
    assert set(LABS) == {code for code in UNITS if "-" in code}
    questions = [Question(lab=k, unit=v[1], op="gt", threshold="2") for k, v in LABS.items()]
    assert len({q.definition() for q in questions}) == len(questions)
    assert not any(label.startswith("LOINC ") for label, _ in LABS.values())
