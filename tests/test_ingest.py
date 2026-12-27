"""PYTEST_DONT_REWRITE

The source never leaves local storage. Cases change only generated variants.
"""

from __future__ import annotations

import csv
import json
import os
import secrets
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import duckdb
import pytest

from secondquery.fixtures import add_faults, derive
from secondquery.ingest import IngestionError, ingest, pseudonym, shift_days
from secondquery.normalize import INGREDIENTS, TEXT_CODES, TEXT_UNITS, UNITS, medication

ROLES = ("patients", "conditions", "medications", "observations")


@pytest.fixture
def folder(tmp_path):
    source = Path(os.getenv("SQ_DATA", ".private/input/coherent-clinical-data-csv"))
    if not source.is_dir():
        pytest.skip("Provide the four source CSVs via SQ_DATA.")
    return derive(source, tmp_path / "derived private inputs", size=4)


@pytest.fixture
def con():
    with duckdb.connect() as db:
        yield db


@pytest.fixture
def secret():
    return secrets.token_bytes(32)


def _read(folder, role):
    with (folder / f"{role}.csv").open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def _write(folder, role, rows):
    with (folder / f"{role}.csv").open("w", encoding="utf-8-sig", newline="") as file:
        # Always rearrange fields to exercise header-based binding.
        out = csv.DictWriter(file, fieldnames=list(reversed(rows[0])))
        out.writeheader()
        out.writerows(rows)


def _check_audit(db, report):
    for role in ROLES:
        info = report["files"][role]
        totals = dict(
            db.execute(
                "SELECT disposition,count(*) FROM audit WHERE source=? GROUP BY 1", [role]
            ).fetchall()
        )
        assert info["input"] == sum(totals.values())
        for result in ("removed", "rejected", "retained"):
            assert totals.get(result, 0) == info[result]
        assert (
            db.execute(
                "SELECT count(DISTINCT source_row) FROM audit WHERE source=?", [role]
            ).fetchone()[0]
            == info["input"]
        )
        if role != "patients":
            assert not db.execute(
                f"SELECT 1 FROM {role} ANTI JOIN patients USING (pid) LIMIT 1"
            ).fetchall()


def test_I01_I02_P01_stable_references_no_source_export(folder, secret, tmp_path):
    pts = _read(folder, "patients")
    raw = pts[0]["Id"]
    token = secrets.token_hex(25)
    pts[0].update(FIRST=token, ADDRESS=token)
    _write(folder, "patients", pts)
    for role in ROLES[1:]:
        rows = _read(folder, role)
        rows[0]["ENCOUNTER"] = raw
        if role == "medications":
            rows[0]["PAYER"] = raw
        _write(folder, role, rows)
    reference = pseudonym(secret, "patient", raw)
    assert reference != pseudonym(secrets.token_bytes(32), "patient", raw)
    refs = {
        pseudonym(secret, domain, raw)
        for domain in ("patient", "encounter", "payer", "name", "address")
    }
    assert len(refs) == 5 and all(len(ref) == 64 for ref in refs)
    expected = {}
    for attempt in range(2):
        dbfile = tmp_path / f"snapshot{attempt}.duckdb"
        with duckdb.connect(str(dbfile)) as db:
            report = ingest(db, folder, secret)
            _check_audit(db, report)
            assert db.execute("SELECT count(*) FROM patients").fetchone()[0] == 4
            assert db.execute(
                "SELECT name_ref,address_ref FROM patients WHERE pid=?", [reference]
            ).fetchone() == (pseudonym(secret, "name", raw), pseudonym(secret, "address", raw))
            assert db.execute(
                "SELECT payer_ref FROM medications WHERE pid=?", [reference]
            ).fetchone()[0] == pseudonym(secret, "payer", raw)
            for role in ROLES[1:]:
                assert db.execute(
                    f"SELECT encounter_ref FROM {role} WHERE pid=?", [reference]
                ).fetchone()[0] == pseudonym(secret, "encounter", raw)
            for role in ROLES:
                got = db.execute(
                    f"SELECT * EXCLUDE (source_row) FROM {role} ORDER BY pid"
                ).fetchall()
                assert got == expected.setdefault(role, got)
        image = dbfile.read_bytes() + json.dumps(report).encode()
        for sentinel in (raw.encode(), token.encode(), secret, secret.hex().encode()):
            assert sentinel not in image
        if attempt == 0:
            folder = folder.rename(tmp_path / "some other set")
            for role in ROLES:
                _write(folder, role, _read(folder, role)[::-1])


@pytest.mark.parametrize(
    "problem",
    [
        "missing",
        "empty",
        "missing_header",
        "repeated_header",
        "quote",
        "blank_row",
        "extra_field",
        "bad_encoding",
    ],
)
def test_I03_no_partial_generation(folder, con, secret, problem):
    file = folder / "observations.csv"
    old = file.read_bytes()
    bad = {
        "empty": b"",
        "missing_header": old.replace(b"PATIENT", b"MISSING", 1),
        "repeated_header": old.replace(b"DATE", b"PATIENT", 1),
        "quote": old + b'"sensitive',
        "blank_row": old + b"\r\n",
        "extra_field": old + b"sensitive," * 18 + b"\n",
        "bad_encoding": old + b"\xff",
    }
    if problem == "missing":
        file.unlink()
    else:
        file.write_bytes(bad[problem])
    with pytest.raises(IngestionError) as exc:
        ingest(con, folder, secret)
    assert "sensitive" not in str(exc.value) and str(folder) not in str(exc.value)
    assert not con.execute("SHOW TABLES").fetchall()
    file.write_bytes(old)
    assert ingest(con, folder, secret)["balanced"]


def test_I04_I05_multiline_duplicate_and_two_errors(folder, con, secret):
    data = _read(folder, "observations")
    data[0]["DESCRIPTION"] = 'Label with a comma,\n\nand "quotes"'
    data += [
        dict(data[0]),
        dict(data[0], ENCOUNTER=data[1]["ENCOUNTER"]),
        dict(data[0], UNITS="other", DATE="2026-02-29"),
    ]
    _write(folder, "observations", data)
    report = ingest(con, folder, secret)
    _check_audit(con, report)
    assert con.execute("""
        SELECT source_row,disposition,representative,reasons FROM audit
        WHERE source='observations' AND source_row>4 ORDER BY 1
    """).fetchall() == [
        (5, "removed", 1, ["exact_duplicate"]),
        (6, "retained", 6, []),
        (7, "rejected", 7, ["invalid_date", "wrong_unit"]),
    ]


def test_I06_ambiguous_people_do_not_multiply_children(folder, con, secret):
    pts = _read(folder, "patients")
    pts += [dict(pts[0]), dict(pts[1], FIRST="different"), dict(pts[2], Id="  ")]
    pts[3]["BIRTHDATE"] = "1960-13-12"
    _write(folder, "patients", pts)
    report = ingest(con, folder, secret)
    _check_audit(con, report)
    info = report["files"]["patients"]
    assert (info["input"], info["retained"], info["rejected"], info["removed"]) == (7, 2, 4, 1)
    assert info["rules"]["missing_key"] == 1 and info["rules"]["conflicting_identity"] == 2
    for role in ROLES[1:]:
        assert report["files"][role]["rules"]["unknown_patient"] == 2


def test_I07_I08_unknown_person_and_blank_optional_fields(folder, con, secret):
    add_faults(folder)
    meds = _read(folder, "medications")
    meds[0].update(ENCOUNTER="", PAYER="", STOP="bad")
    _write(folder, "medications", meds)
    report = ingest(con, folder, secret)
    _check_audit(con, report)
    info = report["files"]["observations"]
    assert info["input"] == 7 and info["rejected"] == 3
    for reason in ("unknown_patient", "invalid_date", "wrong_unit"):
        assert info["rules"][reason] == 1
    assert report["files"]["medications"]["rules"]["ignored_stop"] == 1
    assert con.execute(
        "SELECT payer_ref,encounter_ref,stop_day FROM medications WHERE source_row=1"
    ).fetchone() == (None, None, None)
    assert con.execute("SELECT count(death) FROM patients").fetchone() == (0,)


def test_N01_N03_N06_decimal_unit_and_type_policy(folder, con, secret):
    sample = _read(folder, "observations")[0]
    rows = [
        dict(sample, CODE="10834-0", UNITS="g/dL", VALUE="0.1234567891"),
        dict(sample, CODE="10834-0", UNITS="g/L", VALUE="1.234567891"),
        dict(sample, CODE="3024-7", UNITS="ng/dl"),
        dict(sample, CODE="33914-3", UNITS="mL/min"),
        dict(sample, CODE="1742-6", UNITS="[iU]/L"),
        dict(sample, CODE="72166-2", TYPE="text", VALUE="7", UNITS=""),
        dict(sample, TYPE="text", VALUE="7"),
        dict(sample, UNITS=""),
        dict(sample, CODE="unknown"),
        *(
            dict(sample, VALUE=x)
            for x in ("NaN", "Inf", "", "1e2", "5.69999999999", "100000000000000", "junk")
        ),
    ]
    _write(folder, "observations", rows)
    report = ingest(con, folder, secret)
    _check_audit(con, report)
    info = report["files"]["observations"]
    assert info["retained"] == 4
    rules = info["rules"]
    assert rules["invalid_number"] == 7 and rules["wrong_unit"] == 3
    assert rules["volume_conversion"] == 1 and rules["unit_case"] == 1
    assert rules["unknown_lab"] == 1
    assert con.execute("""
        SELECT value_num, unit, category_ref IS NOT NULL FROM observations ORDER BY source_row
    """).fetchall() == [(Decimal("1.234567891"), "g/L", False)] * 2 + [
        (Decimal(sample["VALUE"]), "ng/dL", False),
        (None, "category", True),
    ]


def test_N01_reviewed_text_markers_are_not_numeric_units(folder, con, secret):
    sample = dict(_read(folder, "observations")[0], TYPE="text", VALUE="7")
    rows = [
        dict(sample, CODE=code, UNITS=unit)
        for code, unit in [
            ("72166-2", ""),
            ("20454-5", "{nominal}"),
            ("85318-4", "ratio"),
            ("69453-9", "null"),
            ("20454-5", "\t"),
            ("72166-2", "mg/dL"),
            ("20454-5", "ratio"),
            ("85318-4", "%"),
            ("69453-9", "{nominal}"),
        ]
    ]
    _write(folder, "observations", rows)
    report = ingest(con, folder, secret)
    info = report["files"]["observations"]
    assert info["rules"]["wrong_unit"] == info["rejected"] == 4
    assert info["rules"]["blank_unit"] == 2
    assert con.execute("""
        SELECT count(*) FROM observations
        WHERE unit='category' AND value_num IS NULL AND category_ref IS NOT NULL
    """).fetchone() == (5,)
    _check_audit(con, report)


def test_N02_all_shifted_days_and_pre_shift_age(folder, con, secret):
    pt = _read(folder, "patients")[0]
    pt.update(BIRTHDATE="2000-02-29", DEATHDATE="2021-04-02")
    _write(folder, "patients", [pt])
    for role in ("conditions", "medications"):
        item = _read(folder, role)[0]
        item.update(START="2018-02-28T23:30:00-05:00", STOP="2018-03-05")
        _write(folder, role, [item, dict(item, START="2018-03-01")])
    obs = _read(folder, "observations")[0]
    _write(
        folder,
        "observations",
        [
            dict(obs, DATE=x)
            for x in (
                "2018-03-01T00:30:00+14:00",
                "2018-03-01T01:30",
                "0000-03-01",
                "2018-03-01T24:00:00Z",
            )
        ],
    )
    report = ingest(con, folder, secret)
    assert report["files"]["observations"]["rules"]["invalid_date"] == 3
    delta = timedelta(days=shift_days(secret, pt["Id"]))
    assert 1 <= abs(delta.days) <= 182
    assert con.execute("SELECT birth,death FROM patients").fetchone() == (
        date(2000, 2, 29) + delta,
        date(2021, 4, 2) + delta,
    )
    for role in ("conditions", "medications"):
        assert con.execute(
            f"SELECT start_day,stop_day FROM {role} ORDER BY source_row"
        ).fetchall() == [
            (day + delta, date(2018, 3, 5) + delta) for day in (date(2018, 2, 28), date(2018, 3, 1))
        ]
    assert con.execute("SELECT day FROM observations").fetchone()[0] == date(2018, 3, 1) + delta
    assert con.execute("SELECT age_years FROM medications ORDER BY source_row").fetchall() == [
        (17,),
        (18,),
    ]


def test_N04_N05_mapped_ingredients_and_uncertain_start(folder, con, secret):
    sample = _read(folder, "medications")[0]
    _write(
        folder,
        "medications",
        [
            dict(sample, DESCRIPTION="METFORMIN hydrochloride 500 MG [Glucophage]"),
            dict(sample, CODE="99911", DESCRIPTION="Sitagliptin 10 mg / metformin 5 MG / ML"),
            dict(sample, DESCRIPTION="acetaminophen"),
            dict(sample, START="invalid"),
            dict(sample, CODE="99912", DESCRIPTION="unknown"),
            dict(sample, CODE="99913", DESCRIPTION="metformin+unknown"),
            dict(sample, DESCRIPTION=""),
        ],
    )
    report = ingest(con, folder, secret)
    _check_audit(con, report)
    info = report["files"]["medications"]
    assert info["retained"] == 3 and info["facts"] == 4
    assert info["rules"]["drug_conflict"] == 1
    assert info["rules"]["unmapped_drug"] == 2
    assert info["rules"]["generic_fallback"] == 1
    assert con.execute("SELECT ingredient FROM uncertain_drugs ORDER BY 1").fetchall() == [
        ("acetaminophen",),
        ("metformin",),
    ]
    assert con.execute(
        "SELECT ingredient FROM medications WHERE source_row=2 ORDER BY 1"
    ).fetchall() == [("metformin",), ("sitagliptin",)]


def test_N02_overflow_cannot_publish(folder, con, secret):
    pt = _read(folder, "patients")[0]
    if shift_days(secret, pt["Id"]) < 0:
        pt["BIRTHDATE"] = "0001-01-01"
    else:
        pt["DEATHDATE"] = "9999-12-31"
    _write(folder, "patients", [pt])
    with pytest.raises(IngestionError, match="outside supported calendar"):
        ingest(con, folder, secret)
    assert not con.execute("SHOW TABLES").fetchall()


def test_mapping_invariants():
    assert set(UNITS).isdisjoint(TEXT_CODES)
    assert TEXT_UNITS.keys() <= TEXT_CODES
    for code, ingredients in INGREDIENTS.items():
        assert ingredients and len(set(ingredients)) == len(ingredients)
        assert medication(code, " / ".join(ingredients)) == (ingredients, "reviewed_product")
    with pytest.raises(ValueError):
        pseudonym(b"", "patient", "demo")
