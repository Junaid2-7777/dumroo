"""PYTEST_DONT_REWRITE

Exercise the independent comparison through the operator publication path.
"""

from __future__ import annotations

import csv
from contextlib import closing
from datetime import timedelta

import pytest

from secondquery import study
from secondquery.fixtures import derive
from secondquery.ledger import IntegrityError
from secondquery.normalize import INGREDIENTS
from secondquery.query import OFFICIAL, Question
from secondquery.reference import _metformin, oracle


def _read(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def _write(path, rows):
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def test_independent_product_controls():
    # The test detects terminology drift. The reference itself imports no
    # production terminology and never invokes the production parser.
    for product, names in INGREDIENTS.items():
        assert _metformin(product, "metformin") == ("metformin" in names)
        for name in names:
            label = f"metformin / {name}"
            assert _metformin("860975", label) == (name == "metformin")
            assert _metformin("99999991", label)
    assert _metformin("860975", "")
    assert _metformin("99999991", "Glucophage")
    assert _metformin("99999991", "metformin HCl 5 MG / ML + Sitagliptin 50 mg")
    assert not _metformin("99999991", "metformin / unknown")
    assert not _metformin("860975", "metformin / sitagliptin")
    assert not _metformin("", "metformin")


@pytest.mark.parametrize(
    "problem",
    [
        "before_birth",
        "bad_timestamp",
        "bad_code",
        "conflicting_label",
        "conflicting_code",
        "ambiguous_mix",
        "unrecognized_component",
    ],
)
def test_uncertain_first_start_blocks_related_questions_only(sample, tmp_path, problem):
    baseline = oracle(sample)
    rx = sample / "medications.csv"
    rows = _read(rx)
    original = rows[0]
    faults = {
        "before_birth": {"START": "0001-01-01"},
        "bad_timestamp": {"START": original["START"][:10] + "T09:00:00+14:01"},
        "bad_code": {"CODE": "bad"},
        "conflicting_label": {"DESCRIPTION": "acetaminophen"},
        "conflicting_code": {"CODE": "243670"},
        "ambiguous_mix": {"DESCRIPTION": "metformin / sitagliptin"},
        "unrecognized_component": {"CODE": "99999991", "DESCRIPTION": "metformin / unknown"},
    }
    # Keep a valid refill in the same file. The bad record must be a distinct,
    # earlier event that would change the index date if accidentally accepted.
    extra = dict(original, START=original["START"][:4] + "-04-01")
    extra.update(faults[problem])
    _write(rx, [extra, *rows])
    assert oracle(sample) == baseline
    with closing(study.prepare(sample, tmp_path / "state")) as db:
        assert db.report["files"]["medications"]["rejected"] == 1
        assert all(db.report["reference"].values())
        assert db.count(OFFICIAL) == {"status": "withheld"}
        assert db.count(Question(drug="metformin")) == {"status": "withheld"}
        assert db.count(Question(diagnosis="44054006"))["count"] == len(rows)


def test_reordered_mixed_case_headers_work_end_to_end(sample, tmp_path):
    for role in study.ROLES:
        file = sample / f"{role}.csv"
        data = _read(file)
        _write(
            file,
            [
                {" " + name.swapcase() + " ": value for name, value in reversed(row.items())}
                for row in data
            ],
        )
    with closing(study.prepare(sample, tmp_path / "state")) as db:
        assert all(db.report["reference"].values())
        assert db.count(OFFICIAL)["count"] == 20
    other = derive(sample, tmp_path / "rederived")
    for role in study.ROLES:
        filename = f"{role}.csv"
        assert list(_read(other / filename)[0]) == list(_read(sample / filename)[0])
    assert study.demonstration(sample)["verified"]


def test_demo_uses_only_layout_and_calendar_seed(sample, tmp_path):
    path = sample / "medications.csv"
    rows = _read(path)
    rows[0].update(DESCRIPTION="metformin / unknown", START="9999-12-31")
    _write(path, rows)
    other = derive(sample, tmp_path / "rederived")
    assert _read(other / "medications.csv")[0]["DESCRIPTION"] == "Metformin"
    assert study.demonstration(sample)["verified"]


def test_clock_rollover_stays_invalid_on_python_314(sample, tmp_path):
    path = sample / "observations.csv"
    rows = _read(path)
    day = rows[0]["DATE"][:10]
    for item, clock in zip(
        rows[:5],
        ("24:00:00", "24:00:00.000Z", "24:00:00+02:00", "23:59:59.99-14:00", "00:00:00+14:00"),
        strict=True,
    ):
        item["DATE"] = f"{day}T{clock}"
    _write(path, rows)
    with closing(study.prepare(sample, tmp_path / "state")) as db:
        assert all(db.report["reference"].values())
        assert db.report["files"]["observations"]["rules"]["invalid_date"] == 3
        assert db.count(OFFICIAL)["count"] == 17


def test_quoted_padding_cleaned_after_duplicate_classification(sample, tmp_path):
    before = oracle(sample)
    for role in study.ROLES:
        path = sample / f"{role}.csv"
        rows = _read(path)
        original = dict(rows[0])
        for key, value in original.items():
            if value:
                rows[0][key] = "\t\u00a0" + value + "\n\u2007"
        if role == "observations":
            # A padding-only difference does not erase an event. Only the
            # second identically padded row is a full-source duplicate.
            rows.extend([dict(rows[0]), original])
        _write(path, rows)
    assert oracle(sample) == before
    with closing(study.prepare(sample, tmp_path / "state")) as db:
        info = db.report["files"]["observations"]
        assert (info["input"], info["removed"], info["retained"]) == (42, 1, 41)
        assert all(db.report["reference"].values())
        assert db.count(OFFICIAL)["count"] == 20


def test_liquid_strengths_retain_ingredients_and_first_day(sample, tmp_path):
    before = oracle(sample)
    path = sample / "medications.csv"
    rows = _read(path)
    rows[0]["DESCRIPTION"] = "METFORMIN HCl 500mg/5mL [Glucophage]"
    rows[1].update(CODE="99999991", DESCRIPTION="Sitagliptin 50 MG / metformin 5 mg / 2.5 mL")
    rows[2].update(CODE="99999992", DESCRIPTION="Glucophage 500mg/mL")
    _write(path, rows)
    assert oracle(sample) == before
    with closing(study.prepare(sample, tmp_path / "state")) as db:
        info = db.report["files"]["medications"]
        assert info["rejected"] == 0
        assert info["facts"] == len(rows) + 1
        assert info["rules"]["generic_fallback"] == 2
        assert db.count(OFFICIAL)["count"] == 20


def test_offset_precision_and_zero_padding_boundaries(sample, tmp_path):
    path = sample / "observations.csv"
    rows = _read(path)
    rows[0]["VALUE"] = "000000000000000005.7000000001"
    rows[1]["VALUE"] = "100000000000000"
    rows[2]["VALUE"] = "5.70000000001"
    for row, zone in zip(
        rows[3:8], ("+14:00", "-14:00", "-14:01", "+24:00", "+00:60"), strict=True
    ):
        row["DATE"] = row["DATE"][:10] + "T00:01:00" + zone
    _write(path, rows)
    with closing(study.prepare(sample, tmp_path / "state")) as db:
        assert all(db.report["reference"].values())
        assert db.report["files"]["observations"]["rejected"] == 5
        assert db.count(OFFICIAL)["count"] == 15


@pytest.mark.parametrize(
    "discrepancy", ["same_size_different_members", "same_members_different_date"]
)
def test_unexplained_reference_disagreement_is_fatal(sample, tmp_path, monkeypatch, discrepancy):
    selected, starts = oracle(sample)
    person = next(iter(selected))
    if discrepancy == "same_size_different_members":
        outsider = next(iter(starts.keys() - selected))
        selected.remove(person)
        selected.add(outsider)
    else:
        starts[person] += timedelta(days=1)
    monkeypatch.setattr(study, "oracle", lambda _: (selected, starts))
    with pytest.raises(IntegrityError, match="reference"):
        study.prepare(sample, tmp_path / "state")
    assert not list((tmp_path / "state").glob("*.duckdb"))
