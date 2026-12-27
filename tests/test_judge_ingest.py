"""PYTEST_DONT_REWRITE

Independent boundary cases on disposable variants of the supplied templates.
"""

import csv
import secrets
from contextlib import closing

import duckdb
import pytest

from secondquery.fixtures import derive
from secondquery.ingest import IngestionError, ingest
from secondquery.normalize import medication
from secondquery.query import OFFICIAL, Question
from secondquery.reference import _metformin
from secondquery.study import prepare


def _read(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _write(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def test_literal_path_even_when_sibling_has_same_size_and_same_study(sample, tmp_path):
    # A sibling differs only on a secondary query. The official reference
    # comparison and source record counts cannot catch the wrong path.
    parent = tmp_path / "f1=trial"
    requested = derive(sample, parent / "folder [2]")
    sibling = derive(sample, parent / "folder 2")
    file = sibling / "conditions.csv"
    rows = _read(file)
    for row in rows[20:]:
        row["CODE"] = "15777000"
    _write(file, rows)
    with closing(prepare(requested, tmp_path / "state")) as db:
        assert db.count(OFFICIAL)["count"] == 20
        assert db.count(Question(diagnosis="44054006"))["count"] == 40


@pytest.mark.parametrize(
    "description",
    [
        "not metformin",
        "METFORMIN-free",
        "no Metformin",
        "Metformin stopped",
        "Metformin with unknown",
        "unmapped, metformin",
        "Metformin or sitagliptin",
        "metformin & unmapped",
        "metformin plus unmapped",
        "allergy to metformin",
    ],
)
def test_ambiguous_labels_cannot_certify_an_exposure(description):
    for code, reason in [("860975", "drug_conflict"), ("99991", "unmapped_drug")]:
        affected, outcome = medication(code, description)
        assert outcome == reason and "metformin" in affected
        assert not _metformin(code, description)


def test_recognized_combo_and_strength_still_work():
    for separator in [" with ", " & ", ", ", " plus ", " / ", "; "]:
        label = f"metformin 1,000 mg{separator}sitagliptin 50mg/5mL"
        assert medication("99991", label) == (("metformin", "sitagliptin"), "generic_fallback")
        assert _metformin("99991", label)


@pytest.mark.parametrize("marker", [b'DESCR"IPTION', b"DESCR\x00IPTION", b'Hemo"globin'])
def test_corrupt_header_or_bare_quote_cannot_publish(sample, marker):
    file = sample / "observations.csv"
    original = file.read_bytes()
    updated = original.replace(
        b"DESCRIPTION" if marker.startswith(b"D") else b"Hemoglobin", marker, 1
    )
    assert updated != original
    file.write_bytes(updated)
    with duckdb.connect() as db:
        with pytest.raises(IngestionError) as exc:
            ingest(db, sample, secrets.token_bytes(32))
        assert not db.execute("SHOW TABLES").fetchall()
        assert str(sample) not in str(exc.value)


def test_mixed_line_endings_multiline_quotes_and_audit(sample, tmp_path):
    file = sample / "observations.csv"
    rows = _read(file)
    rows[0]["DESCRIPTION"] = 'Quoted "label",\r\nnext\n"line"'
    rows.append(dict(rows[0]))
    _write(file, rows)
    file.write_bytes(file.read_bytes().replace(b"\r\n", b"\n", 1))
    with closing(prepare(sample, tmp_path / "state")) as db:
        assert db.count(OFFICIAL)["count"] == 20
        info = db.report["files"]["observations"]
        assert (info["input"], info["retained"], info["removed"]) == (41, 40, 1)
        assert db.con.execute("""
            SELECT representative FROM audit
            WHERE source='observations' AND disposition='removed'
        """).fetchone() == (1,)


@pytest.mark.parametrize("shift", [False, True])
def test_transformation_denominators_and_chronology_warnings(sample, tmp_path, shift):
    people = _read(sample / "patients.csv")
    rx = _read(sample / "medications.csv")
    dx = _read(sample / "conditions.csv")
    labs = _read(sample / "observations.csv")
    people[0]["BIRTHDATE"] += "T12:00:00Z"
    people[0]["DEATHDATE"] = rx[0]["START"][:4] + "-04-30T23:30:00Z"
    labs[0]["VALUE"] = " 101 "
    labs[-1]["DATE"] = "0002-03-01"
    labs[-2]["DATE"] = "invalid long time"
    labs.append(dict(labs[0]))
    dx[0].update(START="", STOP="")
    dx[1].update(START="0002-03-01")
    rx[1].update(CODE="99991", DESCRIPTION="Metformin + Sitagliptin", STOP=rx[1]["START"])
    for role, rows in zip(
        ("patients", "conditions", "medications", "observations"),
        (people, dx, rx, labs),
        strict=True,
    ):
        _write(sample / f"{role}.csv", rows)
    with closing(prepare(sample, tmp_path / "state", shift=shift)) as db:
        assert db.count(OFFICIAL)["count"] == 20
        files = db.report["files"]
        for role, info in files.items():
            retained = 39 if role == "observations" else 40
            assert info["rules"]["patient_key_replaced"] == retained
            with_date = 39 if role == "conditions" else retained
            assert info["rules"]["date_shift_applied"] == (with_date if shift else 0)
        assert files["patients"]["rules"]["birth_time_to_day"] == 1
        assert files["patients"]["rules"]["death_time_to_day"] == 1
        assert files["conditions"]["rules"]["diagnosis_before_birth"] == 1
        assert files["medications"]["facts"] == 41
        assert files["medications"]["rules"]["start_time_to_day"] == 40
        assert files["medications"]["rules"]["stop_time_to_day"] == 1
        assert files["medications"]["rules"]["start_after_recorded_death"] == 1
        rules = files["observations"]["rules"]
        assert rules["time_to_day"] == 39
        assert rules["outer_whitespace_trimmed"] == 2
        assert rules["hba1c_percent_outside_0_to_100"] == 2
        assert rules["observation_after_recorded_death"] == 2
        assert rules["observation_before_birth"] == 1


def test_condition_code_syntax_matches_public_model(sample, tmp_path):
    path = sample / "conditions.csv"
    rows = _read(path)
    for row, code in zip(rows[:5], ("012345", "12345", "1" * 19, "123456", "1" * 18), strict=True):
        row["CODE"] = code
    _write(path, rows)
    with closing(prepare(sample, tmp_path / "state")) as db:
        assert db.report["files"]["conditions"]["rules"]["invalid_code"] == 3
        assert db.count(OFFICIAL)["count"] == 15


@pytest.mark.parametrize("timing", ["before", "missing", "after", "same", "negated"])
def test_unidentified_product_can_block_a_later_refill_only_where_relevant(
    sample, tmp_path, timing
):
    path = sample / "medications.csv"
    rows = _read(path)
    year = rows[0]["START"][:4]
    day = {"before": "-04-30", "after": "-05-02", "same": "-05-01", "negated": "-04-30"}
    extra = dict(
        rows[0],
        CODE="99991",
        DESCRIPTION="No metformin" if timing == "negated" else "",
        START="" if timing == "missing" else year + day[timing],
    )
    aspirin = [dict(row, CODE="243670", DESCRIPTION="Aspirin") for row in rows[20:]]
    _write(path, [*rows, extra, *aspirin])
    with closing(prepare(sample, tmp_path / "state")) as db:
        rules = db.report["files"]["medications"]["rules"]
        assert rules["unidentified_product"] == (0 if timing == "negated" else 1)
        assert rules["unidentified_before_known_start"] == int(timing in {"before", "missing"})
        if timing in {"before", "missing", "negated"}:
            assert db.count(OFFICIAL) == {"status": "withheld"}
        else:
            assert db.count(OFFICIAL)["count"] == 20
        assert db.count(Question(drug="aspirin"))["count"] == 20
        assert db.count(Question(diagnosis="44054006"))["count"] == 40
