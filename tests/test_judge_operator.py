"""Adversarial launcher, audit and demonstration regressions on derived files."""

import json
import socket
from contextlib import closing
from copy import deepcopy

import pytest
from pydantic import ConfigDict

from secondquery import runtime, study
from secondquery.audit import operator_report
from secondquery.query import Question
from tests.test_operator import invoke


def test_demo_needs_the_identifier_guard(sample, monkeypatch):
    class PermissiveQuestion(Question):
        model_config = ConfigDict(extra="ignore", strict=True)

    monkeypatch.setattr(study, "Question", PermissiveQuestion)
    receipt = study.demonstration(sample)
    assert not receipt["verified"]
    assert not receipt["faults"][-1]["passed"]


def test_demo_needs_the_correct_disposition_on_each_row(sample, monkeypatch):
    add = study.add_faults

    def wrong_order(folder):
        rows = add(folder)
        return {**rows, "wrong_unit": rows["invalid_date"], "invalid_date": rows["wrong_unit"]}

    monkeypatch.setattr(study, "add_faults", wrong_order)
    receipt = study.demonstration(sample)
    assert not receipt["verified"]
    assert [f["passed"] for f in receipt["faults"]] == [False, False, True, True]


def test_launcher_rejects_untrusted_options(sample, tmp_path):
    result = invoke(sample, tmp_path / "state", "--port", "marker-invalid")
    assert result.returncode == 2
    assert not result.stdout and json.loads(result.stderr)["status"] == "invalid"
    assert b"marker" not in result.stderr
    assert str(tmp_path).encode() not in result.stderr


def test_launcher_invalidates_stale_audit_even_if_both_state_files_lost(sample, tmp_path):
    root = tmp_path / "owned"
    assert invoke(sample, root, "--no-serve").returncode == 0
    for name in ("identity.key", "history.sqlite"):
        (root / name).unlink()
    for _ in range(2):
        assert invoke(sample, root, "--no-serve").returncode == 2
        assert "source rows" not in (root / "audit.html").read_text(encoding="utf-8")
        for report in ("receipt.json", "audit.json"):
            assert json.loads((root / report).read_text()) == {"status": "unavailable"}
    other = tmp_path / "unrelated"
    other.mkdir()
    audit = other / "audit.json"
    audit.write_text("unrelated")
    assert invoke(sample, other, "--no-serve").returncode == 2
    assert audit.read_text() == "unrelated"


def test_launcher_preserves_source_and_web_assets(sample, tmp_path, monkeypatch):
    monkeypatch.setattr(runtime, "__file__", str(tmp_path / "runtime.py"))
    assets = tmp_path / "static"
    for folder, root in ((sample, assets / "sub"), (assets, tmp_path / "data"), (sample, sample)):
        with pytest.raises(runtime.InUse):
            study.prepare(folder, root)
        assert not (root / "identity.key").exists()
    assert not assets.exists()


def test_loopback_is_listening_before_the_first_import():
    with socket.socket() as spare:
        spare.bind(("127.0.0.1", 0))
        port = spare.getsockname()[1]
    with runtime.loopback(port) as reserved:
        assert reserved.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN)
        with pytest.raises(runtime.InUse), runtime.loopback(port):
            pytest.fail("Second reservation unexpectedly succeeded")


def test_reject_balanced_but_inconsistent_operator_report(sample, tmp_path):
    with closing(study.prepare(sample, tmp_path / "state")) as ready:
        baseline = ready.report
        operator_report(baseline)
        for field, value in (("facts", 0), ("rules", {}), ("rules", {"exact_duplicate": -1})):
            report = deepcopy(baseline)
            report["files"]["conditions"][field] = value
            with pytest.raises(ValueError):
                operator_report(report)
        with pytest.raises(ValueError):
            operator_report({**baseline, "reference": {}})


def test_full_store_check_catches_date_drift_outside_cohort(sample, tmp_path):
    import shutil

    import duckdb

    from tools.benchmark import BenchmarkError, audited_rows, compare_all_dates

    root = tmp_path / "state"
    saved = tmp_path / "copy.duckdb"
    with closing(study.prepare(sample, root)) as ready:
        audited_rows(ready)
        live = root / (ready.report["input_sha256"] + ".duckdb")
    shutil.copyfile(live, saved)
    with closing(study.prepare(sample, root, shift=False)) as ready:
        assert ready.checks["reference"]
    assert set(compare_all_dates(live, saved)) == set(study.ROLES)
    with duckdb.connect(str(saved)) as con:
        con.execute("UPDATE observations SET day=day+1 WHERE source_row=40")
    with pytest.raises(BenchmarkError, match="observations_shift"):
        compare_all_dates(live, saved)


def test_legacy_ownership_requires_corresponding_report(sample, tmp_path):
    from secondquery.__main__ import _invalidate
    from secondquery.ledger import IntegrityError

    unrelated = tmp_path / "foreign"
    unrelated.mkdir()
    for name in ("identity.key", "history.sqlite", "audit.json", "a" * 64 + ".duckdb"):
        (unrelated / name).write_text("keep")
    _invalidate(unrelated)
    (unrelated / "secondquery.workspace").write_text("another product")
    with pytest.raises(IntegrityError):
        _invalidate(unrelated)
    assert (unrelated / "audit.json").read_text() == "keep"

    owned = tmp_path / "legacy"
    with closing(study.prepare(sample, owned)):
        (owned / "secondquery.workspace").unlink()
        _invalidate(owned)
        assert json.loads((owned / "audit.json").read_text()) == {"status": "unavailable"}


def test_benchmark_detects_fact_count_and_ingredient_corruption(sample, tmp_path):
    import duckdb

    from tools.benchmark import BenchmarkError, audited_rows

    root = tmp_path / "state"
    with closing(study.prepare(sample, root)) as ready:
        path = root / (ready.report["input_sha256"] + ".duckdb")
        ready.report["files"]["medications"]["facts"] += 1
        with pytest.raises(BenchmarkError, match="audit_consistency"):
            audited_rows(ready)
    with duckdb.connect(str(path)) as con:
        con.execute("INSERT INTO medications SELECT * FROM medications LIMIT 1")
        ready.con = con
        with pytest.raises(BenchmarkError, match="ingredient_lineage"):
            audited_rows(ready)
