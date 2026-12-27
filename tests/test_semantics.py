"""Study definition, mutation and cross-implementation tests.

PYTEST_DONT_REWRITE
Disable automatic assertion value dumps for tests involving private membership.
All persisted inputs here live only in a temporary folder, derived at test time.
"""

from __future__ import annotations

import csv
import os
import random
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import pytest

from secondquery.fixtures import add_faults, derive
from secondquery.ingest import ingest, pseudonym, shift_days
from secondquery.query import OFFICIAL, members
from secondquery.reference import oracle

# Reproducible, public test material. Never use this in a real study.
_TEST_KEY = bytes(range(32))
_ROLES = ("patients", "conditions", "medications", "observations")


@pytest.fixture(scope="module")
def source() -> Path:
    path = Path(os.getenv("SQ_DATA", ".private/input/coherent-clinical-data-csv"))
    if not path.is_dir():
        pytest.skip("Provide the supplied CSV folder via SQ_DATA.")
    return path


def _read(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _write(folder: Path, role: str, rows: list[dict[str, str]]) -> None:
    with (folder / f"{role}.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


@pytest.fixture
def study(source, tmp_path):
    folder = derive(source, tmp_path / "controlled study")
    rows = [_read(folder / f"{role}.csv") for role in _ROLES]
    return folder, *rows


def _pid(raw: str) -> str:
    return pseudonym(_TEST_KEY, "patient", raw)


def _check_against_csv(con, folder, *, shifted, expected=None):
    """Compare exact membership *and* the first exposure of every treated person."""
    selected, anchors = oracle(folder)
    if expected is not None:
        assert selected == expected, "Reference disagrees with the hand-labeled fixture"
    observed = members(con, OFFICIAL)
    assert observed == {_pid(key) for key in selected}, "Study membership differs"
    first = dict(
        con.execute(
            "SELECT pid, min(start_day) FROM medications "
            "WHERE ingredient = 'metformin' GROUP BY pid"
        ).fetchall()
    )
    wanted = {
        _pid(key): original + timedelta(days=shift_days(_TEST_KEY, key) if shifted else 0)
        for key, original in anchors.items()
    }
    assert first == wanted, "First recorded exposure differs"
    return observed


def _check(study, *, exclude=(), shifted=True):
    folder, patients, *children = study
    for role, rows in zip(_ROLES, [patients, *children], strict=True):
        _write(folder, role, rows)
    expected = {row["Id"] for i, row in enumerate(patients[:20]) if i not in exclude}
    with duckdb.connect() as con:
        report = ingest(con, folder, _TEST_KEY, shift=shifted)
        assert report["balanced"], "Source accounting did not balance"
        selected = _check_against_csv(con, folder, shifted=shifted, expected=expected)
    return selected, report


def test_C01_eighteenth_birthday(study):
    _, people, _, rx, _ = study
    day = date.fromisoformat(rx[0]["START"][:10])
    birthday = day.replace(year=day.year - 18)
    for i, delta in enumerate((1, 0, -1)):
        people[i]["BIRTHDATE"] = (birthday + timedelta(days=delta)).isoformat()
    _check(study, exclude=(0,))


def test_C02_first_ever_before_age_filter_even_if_refill_appears_first(study):
    _, people, dx, rx, labs = study
    people[0]["BIRTHDATE"] = "2000-05-01"
    dx[0]["START"] = "2018-07-01"
    rx[0]["START"] = "2017-05-01T00:00:00Z"
    rx.append(dict(rx[0], START="2020-05-01T12:00:00Z"))
    labs[0]["DATE"] = "2020-05-03T00:00:00Z"
    _check(study, exclude=(0,))
    rx.reverse()
    _check(study, exclude=(0,))


def test_C03_diagnosis_on_any_day_but_only_exact_code(study):
    _, _, dx, rx, _ = study
    day = date.fromisoformat(rx[0]["START"][:10])
    dx[0]["START"] = (day + timedelta(days=7)).isoformat()
    dx[1].update(
        START=(day - timedelta(days=2)).isoformat(), STOP=(day - timedelta(days=1)).isoformat()
    )
    dx[2]["CODE"] = "15777000"  # Keep the diabetes label to catch text matching.
    _check(study, exclude=(2,))


def test_C04_threshold_and_existential_lab(study):
    _, _, _, _, labs = study
    for row, value in zip(labs[:3], ("5.7", "5.6999999999", "5.7000000001"), strict=True):
        row["VALUE"] = value
    later = date.fromisoformat(labs[2]["DATE"][:10]) + timedelta(days=8)
    labs.append(dict(labs[2], DATE=f"{later}T05:00:00Z", VALUE="4"))
    _check(study, exclude=(0, 1))


def test_C05_calendar_as_written_and_bounded_window(study):
    folder, people, _, rx, labs = study
    day = date.fromisoformat(rx[0]["START"][:10])
    for i, delta in enumerate((0, 1, -1, 2, 3)):
        labs[i]["DATE"] = f"{day + timedelta(days=delta)}T23:55:00Z"
    # UTC conversion would move this same-day test into tomorrow.
    labs[0]["DATE"] = f"{day}T23:55:00-04:00"
    # And this next-day measurement into the same day.
    labs[1]["DATE"] = f"{day + timedelta(days=1)}T01:00:00+05:30"
    rx.append(dict(rx[1], START=f"{day + timedelta(days=10)}T08:00:00Z"))
    _check(study, exclude=(0, 2))
    with duckdb.connect() as con:
        ingest(con, folder, _TEST_KEY)
        request = OFFICIAL.model_copy(update={"max_days": 2})
        result = members(con, request)
        expected = {_pid(p["Id"]) for i, p in enumerate(people[:20]) if i not in (0, 2, 4)}
        assert result == expected, "Day 1 through day 2 must include both endpoints"


def test_C06_join_multiplicity(study):
    _, _, dx, rx, labs = study
    day = date.fromisoformat(rx[0]["START"][:10]) + timedelta(days=5)
    dx.append(dict(dx[0], START=day.isoformat()))
    rx.append(dict(rx[0], START=f"{day}T00:05:00Z"))
    labs.append(dict(labs[0], DATE=f"{day}T13:45:00Z", VALUE="8.1"))
    _check(study)


def test_C07_moving_only_qualifying_lab_changes_membership(study):
    _, people, _, rx, labs = study
    original, _ = _check(study)
    labs[0]["DATE"] = rx[0]["START"]
    changed, _ = _check(study, exclude=(0,))
    assert changed == original - {_pid(people[0]["Id"])}, "Unexpected affected patient"


def test_C08_shuffle_and_exact_duplicates(study):
    folder, people, dx, rx, labs = study
    original, _ = _check(study)
    expected = {p["Id"] for p in people[:20]}
    rng = random.Random(27122026)
    for role, rows in zip(_ROLES, (people, dx, rx, labs), strict=True):
        rows.extend([rows[0].copy(), rows[-1].copy()])
        rng.shuffle(rows)
        _write(folder, role, rows)
    with duckdb.connect() as con:
        report = ingest(con, folder, _TEST_KEY)
        assert report["balanced"]
        for role in _ROLES:
            assert report["files"][role]["removed"] == 2, "Incorrect duplicate accounting"
        changed = _check_against_csv(con, folder, shifted=True, expected=expected)
        assert changed == original, "Table order or duplication changed the cohort"


def test_C09_shift_dates_preserves_membership_and_intervals(study):
    folder, people, dx, rx, labs = study
    # Two birthday boundaries across a leap day and two leap-day births.
    for i, (birth, first) in enumerate(
        (
            ("2002-02-28", "2020-02-28"),
            ("2002-03-01", "2020-02-29"),
            ("2004-02-29", "2022-02-28"),
            ("2004-02-29", "2022-03-01"),
        )
    ):
        people[i].update(BIRTHDATE=birth, DEATHDATE="2024-01-01")
        rx[i].update(START=f"{first}T00:00:00Z", STOP="2023-02-05T00:00:00Z")
        dx[i].update(START=first, STOP="2023-01-01")
        labs[i]["DATE"] = f"{date.fromisoformat(first) + timedelta(days=1)}T20:10:00Z"
    before, _ = _check(study, shifted=False, exclude=(1, 2))
    after, _ = _check(study, shifted=True, exclude=(1, 2))
    assert before == after, "Shifted membership differs despite equivalent input"
    with duckdb.connect() as con:
        ingest(con, folder, _TEST_KEY, shift=True)
        shifted = {
            row[0]: row[1:]
            for row in con.execute(
                "SELECT pid, birth, death, c.start_day, c.stop_day, "
                "m.start_day, m.stop_day, o.day FROM patients "
                "JOIN conditions c USING (pid) JOIN medications m USING (pid) "
                "JOIN observations o USING (pid)"
            ).fetchall()
        }
        # This particular pair must actually expose the naive approach. Both
        # versions count one person, but the shifted birthday picks the other.
        naive = []
        for person in people[:2]:
            birth, _, _, _, start, _, _ = shifted[_pid(person["Id"])]
            naive.append(start >= birth.replace(year=birth.year + 18))
        assert naive == [False, True], "The leap-day negative control lost its sensitivity"
        for i, person in enumerate(people):
            raw = person["Id"]
            delta = timedelta(days=shift_days(_TEST_KEY, raw))
            originals = (
                person["BIRTHDATE"],
                person["DEATHDATE"],
                dx[i]["START"],
                dx[i]["STOP"],
                rx[i]["START"],
                rx[i]["STOP"],
                labs[i]["DATE"],
            )
            wanted = tuple(
                date.fromisoformat(value[:10]) + delta if value else None for value in originals
            )
            assert shifted.get(_pid(raw)) == wanted, "One patient's dates shifted inconsistently"


def test_derived_faults_and_no_source_overwrite(source, study):
    folder = study[0]
    with pytest.raises(ValueError):
        derive(source, source)
    with pytest.raises(FileExistsError):
        derive(source, folder)
    baseline = oracle(folder)
    add_faults(folder)
    assert oracle(folder) == baseline, "Bad inputs changed the reference result"
    with duckdb.connect() as con:
        report = ingest(con, folder, _TEST_KEY)
        assert report["files"]["observations"]["rejected"] == 3
        _check_against_csv(con, folder, shifted=True, expected=baseline[0])


def test_C07_equal_totals_do_not_prove_equal_membership(study):
    folder, people, _, _, labs = study
    original, _ = _check(study)
    # Move a qualifying value to a different person, keeping the distribution.
    labs[0]["VALUE"], labs[-1]["VALUE"] = labs[-1]["VALUE"], labs[0]["VALUE"]
    _write(folder, "observations", labs)
    wanted = {row["Id"] for row in people[1:20]} | {people[-1]["Id"]}
    with duckdb.connect() as con:
        ingest(con, folder, _TEST_KEY)
        changed = _check_against_csv(con, folder, shifted=True, expected=wanted)
    assert len(original) == len(changed)
    assert changed != original, "The query ignored a change in underlying membership"


def test_varied_event_histories_with_known_eligibility(source, tmp_path):
    """Label first, then generate each history independently of both implementations."""
    folder = derive(source, tmp_path / "challenger", 320)
    people, dx, rx, labs = [_read(folder / f"{role}.csv") for role in _ROLES]
    rng = random.Random(28122026)
    passing = set()
    for i, person in enumerate(people):
        # Two qualifying variants, then six ways a plausible history can fail.
        case = i % 8
        if case in (0, 1):
            passing.add(person["Id"])
        anchor = date(rng.randrange(1980, 2020), rng.randrange(1, 13), rng.randrange(1, 28))
        age = 17 if case == 2 else rng.randrange(18, 80)
        person["BIRTHDATE"] = anchor.replace(year=anchor.year - age).isoformat()
        rx[i]["START"] = f"{anchor}T04:00:00Z"
        if case == 3:
            rx[i].update(CODE="243670", DESCRIPTION="Aspirin")
        else:
            # The refill is after the observation. It does not replace the anchor.
            later = anchor + timedelta(days=900)
            rx.append(dict(rx[i], START=f"{later}T07:00:00Z"))
        dx[i]["START"] = (anchor + timedelta(days=rng.randrange(-500, 500))).isoformat()
        if case == 4:
            dx[i]["CODE"] = "15777000"
        lag = {5: -1, 6: 0}.get(case, rng.randrange(1, 366))
        day = anchor + timedelta(days=lag)
        labs[i].update(
            DATE=f"{day}T16:00:00Z",
            VALUE="5.7" if case == 7 else rng.choice(("6.2", "5.71", "7.9")),
        )
        if case == 1:
            labs.append(dict(labs[i], VALUE="5.2", DATE=f"{day + timedelta(days=1)}T08:00:00Z"))
    for role, rows in zip(_ROLES, (people, dx, rx, labs), strict=True):
        rng.shuffle(rows)
        _write(folder, role, rows)
    with duckdb.connect() as con:
        ingest(con, folder, _TEST_KEY)
        _check_against_csv(con, folder, shifted=True, expected=passing)


@pytest.mark.skipif(
    os.getenv("SQ_FULL_TEST") != "1", reason="Set SQ_FULL_TEST=1 for raw CSV comparison"
)
def test_official_source_differential(source, tmp_path):
    # pytest normally retains the last few test directories. Delete this
    # full-size local database as soon as its connection has closed.
    with (
        TemporaryDirectory(dir=tmp_path) as work,
        duckdb.connect(str(Path(work) / "study.duckdb")) as con,
    ):
        report = ingest(con, source, _TEST_KEY, shift=True)
        assert report["balanced"]
        _check_against_csv(con, source, shifted=True)
