"""Controlled variants of the supplied records for private tests and demonstrations.

These functions never modify the source. Only public clinical vocabulary and
the input layout are preserved. No person, encounter or payer is copied.
"""

from __future__ import annotations

import csv
from datetime import date, timedelta
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

_ROLES = ("patients", "conditions", "medications", "observations")
_MARKER = ".secondquery-derived"


def _template(path: Path) -> tuple[list[str], dict[str, str]]:
    """Keep original headers while reading a canonical row for the fixture."""
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, strict=True)
        keys = reader.fieldnames
        if not keys:
            raise ValueError("A source header is required for the fixture.")
        canonical = [key.strip().upper() for key in keys]
        if not all(canonical) or len(set(canonical)) != len(canonical):
            raise ValueError("Ambiguous source header.")
        reader.fieldnames = canonical
        return keys, next(reader, {})


def _values(columns: list[str], row: dict[str, str]) -> list[str]:
    return [row.get(key.strip().upper(), "") for key in columns]


def _id(role: str, index: int) -> str:
    # Ordinals are confined to a disposable test population, not a privacy mechanism.
    return str(uuid5(NAMESPACE_URL, f"secondquery:derived:{role}:{index}"))


def _measurement(index: int) -> str:
    # Two nested refinements of the baseline. Only one can safely be released.
    if index < 10:
        return "8"
    if index < 19:
        return "6.5"
    return "5.8" if index == 19 else "5.5"


def derive(source: Path, target: Path, size: int = 40) -> Path:
    """Write a separate, ordered population from one template per input file.

    The default example supports a permitted count, a withheld refinement and
    a useful follow-up. Larger populations add nonqualifying patients.
    """
    if size < 1:
        raise ValueError("Fixture size must be positive.")
    if source.resolve() == target.resolve():
        raise ValueError("A separate output folder is required.")
    templates = {role: _template(source / f"{role}.csv") for role in _ROLES}
    target.mkdir(parents=True, exist_ok=True)
    if any(target.iterdir()):
        raise FileExistsError("Choose an empty folder for the fixture.")

    med = templates["medications"][1]
    # Fix a month and day so the fixture supports predictable anniversary tests.
    try:
        year = date.fromisoformat(med["START"][:10]).year
        if not 37 <= year < 9999:
            raise ValueError("Fixture dates must allow shifts.")
        start = date(year, 5, 1)
        birth = date(year - 35, 5, 1)
    except (KeyError, TypeError, ValueError):
        start, birth = date(2020, 5, 1), date(1985, 5, 1)
    later = start + timedelta(days=1)
    for role, (keys, _) in templates.items():
        with (target / f"{role}.csv").open("x", encoding="utf-8", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(keys)
            for i in range(size):
                person = _id("person", i)
                row = {}
                if role == "patients":
                    row.update(ID=person, BIRTHDATE=birth.isoformat())
                else:
                    row.update(PATIENT=person, ENCOUNTER=_id(role, i))
                    if role == "conditions":
                        row.update(START=start.isoformat(), CODE="44054006", DESCRIPTION="Diabetes")
                    elif role == "medications":
                        row.update(
                            START=f"{start}T09:00:00Z",
                            PAYER=_id("payer", i),
                            CODE="860975",
                            DESCRIPTION="Metformin",
                        )
                    else:
                        row.update(
                            DATE=f"{later}T10:00:00Z",
                            CODE="4548-4",
                            DESCRIPTION="Hemoglobin A1c/Hemoglobin.total in Blood",
                            VALUE=_measurement(i),
                            UNITS="%",
                            TYPE="numeric",
                        )
                writer.writerow(_values(keys, row))
    (target / _MARKER).touch(exist_ok=False)
    return target


def add_faults(folder: Path) -> dict[str, int]:
    """Return the private ordinal of each injected fault, never its contents."""
    path = folder / "observations.csv"
    if not (folder / _MARKER).is_file() or path.is_symlink() or path.stat().st_nlink != 1:
        raise ValueError("Faults may only be appended to a generated fixture.")
    columns, _ = _template(path)
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, strict=True)
        reader.fieldnames = [key.strip().upper() for key in reader.fieldnames]
        rows = list(reader)
    if len(rows) < 2:
        raise ValueError("Two generated observations are required.")
    # Use nonqualifying templates from the default example. Accidentally
    # accepting the high value with the wrong unit would change membership.
    faults = {
        "invalid_date": dict(rows[-1], DATE="2020-04-31T10:00:00Z", VALUE="8"),
        "wrong_unit": dict(rows[-2], UNITS="mg/dL", VALUE="8"),
        "unknown_patient": dict(rows[-1], PATIENT=_id("orphan", 0), VALUE="8"),
    }
    with path.open("a", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerows(_values(columns, row) for row in faults.values())
    return {reason: len(rows) + offset for offset, reason in enumerate(faults, 1)}
