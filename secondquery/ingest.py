"""Strictly local CSV ingestion, with a private disposition for every record."""

from __future__ import annotations

import csv
import functools
import glob
import hashlib
import hmac
import time
from collections.abc import Iterator
from pathlib import Path
from typing import TextIO

import duckdb

from .normalize import TEXT_CODES, TEXT_UNITS, UNITS, medication


class IngestionError(ValueError):
    """Safe to show the operator. No paths, row values or raw parser errors."""


_REQUIRED = {
    "patients": ("id", "birthdate", "deathdate"),
    "conditions": ("patient", "code", "start", "stop"),
    "medications": ("patient", "code", "description", "start", "stop"),
    "observations": ("patient", "code", "date", "value", "type", "units"),
}
_OPTIONAL = {
    "patients": (),
    "conditions": ("encounter",),
    "medications": ("encounter", "payer"),
    "observations": ("encounter",),
}
_DATE_FIELDS = {
    "patients": ("birth", "death"),
    "conditions": ("start_day", "stop_day"),
    "medications": ("start_day", "stop_day"),
    "observations": ("day",),
}

# Validate the complete date or ISO timestamp. Extract the printed calendar
# day without ever applying an offset or changing the session timezone.
_ISO = (
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
    r"([T ]([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9](\.[0-9]+)?"
    r"(Z|[+-]((0[0-9]|1[0-3]):[0-5][0-9]|14:00))?)?"
)
_DECIMAL = r"[+-]?([0-9]+(\.[0-9]{1,10})?|\.[0-9]{1,10})"
# Match Python str.strip() on valid UTF-8. DuckDB's default trim misses tabs,
# newlines, vertical tabs and several separators. Keep raw duplicate keys intact.
_SPACE = r"[\s\pZ\x0B\x1C-\x1F\x{85}]"
_OUTER_SPACE = rf"^{_SPACE}+|{_SPACE}+$"


def pseudonym(secret: bytes, domain: str, raw: str) -> str:
    """Study-specific full-length keyed reference with separated ID domains."""
    if not secret or not domain or "\0" in domain:
        raise ValueError("Missing study secret or invalid reference type.")
    message = f"secondquery:v1\0{domain}\0{raw}".encode()
    return hmac.digest(secret, message, hashlib.sha256).hex()


def shift_days(secret: bytes, raw: str) -> int:
    """One deterministic nonzero displacement per person, up to 182 days."""
    index = int(pseudonym(secret, "offset", raw)[:16], 16) % 364
    return index - 182 if index < 182 else index - 181


def _date(column: str) -> str:
    return (
        f"CASE WHEN regexp_full_match({column}, '{_ISO}') "
        f"AND left({column},4) <> '0000' THEN try_cast(left({column},10) AS DATE) END"
    )


def _checked_lines(stream: TextIO, role: str) -> Iterator[str]:
    """Check the one boundary csv.reader(strict=True) permits inside bare text.

    A quote may open a field only at a record start or after a delimiter.
    Keep track across physical lines because quoted fields can contain newlines.
    csv.reader still checks closing quotes, record lengths and end of file.
    """
    quoted = False
    for line in stream:
        if "\0" in line:
            raise IngestionError(f"{role}: invalid CSV character.")
        if '"' in line:
            index = line.find('"')
            while index >= 0:
                if quoted and line.startswith('""', index):
                    index = line.find('"', index + 2)
                    continue
                if not quoted and index and line[index - 1] != ",":
                    raise IngestionError(f"{role}: quote inside an unquoted CSV field.")
                quoted = not quoted
                index = line.find('"', index + 1)
        yield line


def _inspect_csv(path: Path, role: str) -> tuple[list[str], int, bool]:
    """Establish record boundaries independently of the database parser."""
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(_checked_lines(stream, role), strict=True)
        names = [s.strip().lower() for s in next(reader, [])]
        if (
            not set(_REQUIRED[role]) <= set(names)
            or len(names) != len(set(names))
            or "" in names
            or reader.line_num != 1
        ):
            raise IngestionError(f"{role}: missing or ambiguous header.")
        # Even strict database readers can skip blank lines or an unfinished
        # final quote. A skipped record invalidates all later audit ordinals.
        count = 0
        for row in reader:
            count += 1
            if len(row) != len(names):
                raise IngestionError(f"{role}: invalid CSV record.")
        mixed_newlines = isinstance(stream.newlines, tuple)
    return names, count, mixed_newlines


def _scan(con, path: Path, role: str) -> None:
    """Only internal column names appear in SQL. Keep logical CSV ordinals."""
    names, count, mixed_newlines = _inspect_csv(path, role)
    # Positional aliases keep unused fields in duplicate comparison without
    # creating a SQL identifier or an expression from untrusted header text.
    schema = ", ".join(f"'f{i}':'VARCHAR'" for i in range(len(names)))
    columns = ", ".join(f"f{i}" for i in range(len(names)))
    # DuckDB's strict scanner rejects even valid mixtures of LF and CRLF.
    # Permit these only after checking every record with the strict reader.
    # Paths are literal, including folders such as [2] and f1=value.
    strict = "false" if mixed_newlines else "true"
    con.execute(
        f"""
        CREATE TEMP TABLE sq_source AS
        SELECT row_number() OVER () AS source_row, hash({columns}) AS bucket, *
        FROM read_csv(?, header=true, auto_detect=false, columns={{{schema}}},
                      delim=',', quote='"', escape='"', strict_mode={strict},
                      parallel=false, ignore_errors=false, hive_partitioning=false)
        """,
        [glob.escape(str(path.resolve()))],
    )
    if con.execute("SELECT count(*) FROM sq_source").fetchone()[0] != count:
        raise IngestionError(f"{role}: parser disagreement.")
    # Hash collisions can at most create extra candidates. Equality over
    # every original column is required before any record is removed.
    con.execute(f"""
        CREATE TEMP TABLE sq_duplicates AS
        SELECT source_row, min(source_row) OVER (PARTITION BY {columns}) AS original_row
        FROM sq_source SEMI JOIN (
            SELECT bucket FROM sq_source GROUP BY bucket HAVING count(*) > 1
        ) USING (bucket)
    """)
    fields, raw, cleaned_fields = [], [], []
    for col in _REQUIRED[role] + _OPTIONAL[role]:
        value = "NULL::VARCHAR"
        if col in names:
            source = f"f{names.index(col)}"
            cleaned = f"regexp_replace({source}, '{_OUTER_SPACE}', '', 'g')"
            value = f"nullif({cleaned}, '')"
            raw.append(f"coalesce(strlen({source}), 0)")
            cleaned_fields.append(f'coalesce(strlen("{col}"), 0)')
        fields.append(f'{value} AS "{col}"')
    # Trimming only removes bytes. Comparing lengths reuses the cleaned fields
    # and keeps raw text out of later phases of the pipeline.
    con.execute(f"""
        CREATE TEMP VIEW sq_records AS
        SELECT * EXCLUDE (raw_length), raw_length > ({" + ".join(cleaned_fields)}) AS trimmed
        FROM (
            SELECT source_row, coalesce(original_row,source_row) AS representative,
                   {", ".join(fields)}, {" + ".join(raw)} AS raw_length
            FROM sq_source LEFT JOIN sq_duplicates USING (source_row)
        )
    """)


def _classify(con, role: str, errors: dict[str, str], changes: dict[str, str]) -> dict:
    """Keep terminal outcomes disjoint and count overlapping rules separately."""
    failures = ", ".join(f"CASE WHEN {test} THEN '{rule}' END" for rule, test in errors.items())
    con.execute(f"""
        CREATE TEMP TABLE sq_decisions AS
        SELECT source_row, representative, reasons,
               CASE WHEN len(reasons)>0 THEN 'rejected'
                    WHEN representative<>source_row THEN 'removed'
                    ELSE 'retained' END AS disposition
        FROM (
            SELECT source_row, representative,
                   list_filter([{failures}], reason -> reason IS NOT NULL) AS reasons
            FROM sq_check
        )
    """)
    con.execute(
        """
        INSERT INTO audit
        SELECT ?, source_row, disposition, representative,
               CASE WHEN disposition='removed' THEN ['exact_duplicate'] ELSE reasons END
        FROM sq_decisions
    """,
        [role],
    )

    counts = dict(
        con.execute("SELECT disposition, count(*) FROM sq_decisions GROUP BY 1").fetchall()
    )
    result = {name: counts.get(name, 0) for name in ("retained", "removed", "rejected")}
    result["input"] = con.execute("SELECT count(*) FROM sq_source").fetchone()[0]
    if sum(counts.values()) != result["input"]:
        raise IngestionError(f"{role}: row balance failed.")
    rules = dict(
        con.execute("""
        SELECT reason, count(*) FROM (SELECT unnest(reasons) AS reason FROM sq_decisions)
        GROUP BY reason
    """).fetchall()
    )
    rules["exact_duplicate"] = result["removed"]
    # Include zeroes to distinguish an executed rule with no hits from an
    # unavailable check. A source row can trigger more than one rule.
    for key in errors:
        rules.setdefault(key, 0)
    changes = {"outer_whitespace_trimmed": "trimmed", **changes}
    metrics = ", ".join(f"count(*) FILTER (WHERE {test})" for test in changes.values())
    hits = con.execute(f"SELECT {metrics} FROM sq_check").fetchone()
    rules.update(zip(changes, hits, strict=True))
    result["rules"] = dict(sorted(rules.items()))
    con.execute("DROP VIEW IF EXISTS sq_history")
    con.execute("DROP VIEW sq_records")
    con.execute("DROP TABLE sq_duplicates")
    con.execute("DROP TABLE sq_source")
    con.execute("""
        CREATE TEMP VIEW sq_keep AS
        SELECT s.* FROM sq_check s SEMI JOIN (
            SELECT source_row FROM sq_decisions WHERE disposition='retained'
        ) USING(source_row)
    """)
    return result


def _patients(con, shift: bool) -> dict:
    con.execute(f"""
        CREATE TEMP TABLE sq_check AS
        SELECT *, {_date("birthdate")} AS dob, {_date("deathdate")} AS dod,
               count(DISTINCT representative) OVER (PARTITION BY id) AS versions
        FROM sq_records
    """)
    result = _classify(
        con,
        "patients",
        {
            "missing_key": "id IS NULL",
            "conflicting_identity": "id IS NOT NULL AND versions>1",
            "invalid_birth": "dob IS NULL",
        },
        {
            "blank_death": "deathdate IS NULL",
            "ignored_death": "deathdate IS NOT NULL AND (dod IS NULL OR dod<dob)",
            "birth_time_to_day": "length(birthdate)>10 AND dob IS NOT NULL",
            "death_time_to_day": "length(deathdate)>10 AND dod IS NOT NULL",
        },
    )
    con.execute(f"""
        CREATE TEMP TABLE sq_people AS
        SELECT id AS raw_key, sq_ref('patient', id) AS pid, dob,
               CASE WHEN dod >= dob THEN dod END AS dod, source_row,
               {"sq_shift(id)" if shift else "0"} AS delta
        FROM sq_keep
    """)
    con.execute("""
        CREATE TABLE patients AS
        SELECT pid, dob+delta AS birth, dod+delta AS death, source_row,
               sq_ref('name',raw_key) AS name_ref, sq_ref('address',raw_key) AS address_ref
        FROM sq_people
    """)
    con.execute("CREATE UNIQUE INDEX unique_person ON patients(pid)")
    return result


def _common_errors(code_pattern: str) -> dict[str, str]:
    return {
        "missing_key": "patient IS NULL",
        "unknown_patient": "patient IS NOT NULL AND pid IS NULL",
        "invalid_code": f"code IS NULL OR NOT regexp_full_match(code,'{code_pattern}')",
    }


def _history_changes() -> dict[str, str]:
    return {
        "blank_encounter": "encounter IS NULL",
        "blank_stop": "stop IS NULL",
        "ignored_stop": "stop IS NOT NULL AND (stop_date IS NULL OR stop_date < start_date)",
        "start_time_to_day": "length(start)>10 AND start_date IS NOT NULL",
        "stop_time_to_day": "length(stop)>10 AND stop_date IS NOT NULL",
        "start_after_recorded_death": "start_date > dod",
    }


def _start_stop(con) -> None:
    con.execute(f"""
        CREATE TEMP VIEW sq_history AS
        SELECT r.*, p.pid, p.dob, p.dod, p.delta, {_date("start")} AS start_date,
               {_date("stop")} AS stop_date
        FROM sq_records r LEFT JOIN sq_people p ON r.patient = p.raw_key
    """)


def _conditions(con) -> dict:
    _start_stop(con)
    con.execute("CREATE TEMP TABLE sq_check AS SELECT * FROM sq_history")
    result = _classify(
        con,
        "conditions",
        {
            **_common_errors("[1-9][0-9]{5,17}"),
            "invalid_date": "start IS NOT NULL AND start_date IS NULL",
        },
        {
            **_history_changes(),
            "undated_diagnosis": "start IS NULL",
            "diagnosis_before_birth": "start_date < dob",
        },
    )
    con.execute("""
        CREATE TABLE conditions AS
        SELECT pid, code, start_date+delta AS start_day,
               CASE WHEN stop_date >= start_date OR start_date IS NULL
                    THEN stop_date+delta END AS stop_day,
               source_row, sq_ref('encounter',encounter) AS encounter_ref
        FROM sq_keep
    """)
    return result


def _medications(con) -> dict:
    _start_stop(con)
    # Parse each vocabulary pair once, not once per prescription.
    con.execute("""
        CREATE TEMP TABLE sq_catalog (
            product VARCHAR, label VARCHAR, ingredients VARCHAR[], mapping VARCHAR
        )
    """)
    vocabulary = con.execute("SELECT DISTINCT code,description FROM sq_records").fetchall()
    if vocabulary:
        con.executemany(
            "INSERT INTO sq_catalog VALUES (?,?,?,?)",
            [(c, d, *medication(c or "", d or "")) for c, d in vocabulary],
        )
    con.execute("""
        CREATE TEMP TABLE sq_check AS
        SELECT h.*, c.ingredients, c.mapping
        FROM sq_history h JOIN sq_catalog c
          ON h.code IS NOT DISTINCT FROM c.product
         AND h.description IS NOT DISTINCT FROM c.label
    """)
    result = _classify(
        con,
        "medications",
        {
            **_common_errors("[0-9]{1,18}"),
            "invalid_date": "start_date IS NULL",
            "before_birth": "start_date < dob",
            "drug_conflict": "mapping='drug_conflict'",
            "unmapped_drug": "mapping='unmapped_drug'",
        },
        {
            **_history_changes(),
            "blank_payer": "payer IS NULL",
            "unidentified_product": "len(ingredients)=0",
            "combination": "len(ingredients)>1",
            **{
                name: f"mapping='{name}'"
                for name in ("code_only", "generic_fallback", "reviewed_product")
            },
        },
    )
    # If the earliest known exposure cannot be placed, a later prescription
    # must never quietly stand in for it. The count gate reads this table.
    con.execute("""
        CREATE TABLE uncertain_drugs AS
        SELECT DISTINCT unnest(ingredients) AS ingredient FROM sq_check
        WHERE pid IS NOT NULL AND source_row IN (
            SELECT source_row FROM sq_decisions WHERE disposition='rejected'
        )
    """)
    con.execute("""
        CREATE TABLE medications AS
        SELECT pid, code, unnest(ingredients) AS ingredient,
               start_date+delta AS start_day,
               CASE WHEN stop_date>=start_date THEN stop_date+delta END AS stop_day,
               (year(start_date)-year(dob)
                 - (month(start_date)*100+day(start_date) < month(dob)*100+day(dob))::INT
               )::INT AS age_years,
               source_row, sq_ref('encounter',encounter) AS encounter_ref,
               sq_ref('payer',payer) AS payer_ref
        FROM sq_keep
    """)
    # A completely unidentified product carries no ingredient to flag.
    # Check whether it could displace an accepted first date for this same
    # person. Compare shifted dates on both sides, even for unknown starts.
    result["rules"]["unidentified_before_known_start"] = 0
    if result["rules"]["unidentified_product"]:
        con.execute("""
            CREATE TEMP TABLE sq_at_risk AS
            SELECT unknown.source_row, firsts.ingredient
            FROM sq_check unknown
            JOIN (
                SELECT pid, ingredient, min(start_day) AS first_day
                FROM medications GROUP BY pid, ingredient
            ) firsts USING (pid)
            WHERE len(unknown.ingredients)=0 AND
                  (unknown.start_date IS NULL OR unknown.start_date+unknown.delta < first_day)
        """)
        result["rules"]["unidentified_before_known_start"] = con.execute(
            "SELECT count(DISTINCT source_row) FROM sq_at_risk"
        ).fetchone()[0]
        con.execute("""
            INSERT INTO uncertain_drugs
            SELECT ingredient FROM sq_at_risk EXCEPT SELECT ingredient FROM uncertain_drugs
        """)
        con.execute("DROP TABLE sq_at_risk")
    con.execute("DROP TABLE sq_catalog")
    return result


def _observations(con) -> dict:
    con.execute("CREATE TEMP TABLE sq_units (code VARCHAR, kind VARCHAR, canonical VARCHAR)")
    con.executemany(
        "INSERT INTO sq_units VALUES (?,?,?)",
        [
            *((code, "numeric", unit) for code, unit in UNITS.items()),
            *((code, "text", TEXT_UNITS.get(code)) for code in TEXT_CODES),
        ],
    )
    con.execute(f"""
        CREATE TEMP TABLE sq_check AS
        WITH parsed AS (
            SELECT r.source_row, r.representative, r.code, r.encounter, r.units, r.trimmed,
                   r.patient IS NULL AS missing_patient, length(r.date)>10 AS has_time,
                   r.value IS NULL AS missing_value,
                   CASE WHEN u.kind='text' THEN r.value END AS category,
                   p.pid, p.dob, p.dod, p.delta, u.kind, u.canonical,
                   {_date("r.date")} AS observed,
                   lower(r.type) AS value_type,
                   CASE WHEN regexp_full_match(r.value,'{_DECIMAL}')
                        THEN try_cast(r.value AS DECIMAL(24,10)) END AS amount,
                   (r.code='10834-0' AND r.units='g/dL') AS convert_volume,
                   (r.code='3024-7' AND r.units='ng/dl') AS adjust_case
            FROM sq_records r LEFT JOIN sq_people p ON r.patient=p.raw_key
            LEFT JOIN sq_units u ON r.code=u.code
        )
        SELECT * EXCLUDE (amount), CASE WHEN convert_volume THEN try_cast(amount*10 AS DECIMAL(24,10))
                       ELSE amount END AS converted
        FROM parsed
    """)
    result = _classify(
        con,
        "observations",
        {
            "missing_key": "missing_patient",
            "unknown_patient": "NOT missing_patient AND pid IS NULL",
            "unknown_lab": "kind IS NULL",
            "invalid_date": "observed IS NULL",
            "invalid_type": "value_type IS DISTINCT FROM kind",
            "missing_value": "missing_value",
            "invalid_number": "value_type='numeric' AND converted IS NULL",
            "wrong_unit": (
                "(kind='numeric' AND (units IS NULL OR "
                "(units<>canonical AND NOT convert_volume AND NOT adjust_case))) OR "
                "(kind='text' AND units IS NOT NULL AND units IS DISTINCT FROM canonical)"
            ),
        },
        {
            "blank_encounter": "encounter IS NULL",
            "blank_unit": "units IS NULL",
            "categorical": "kind='text'",
            "volume_conversion": "convert_volume AND converted IS NOT NULL",
            "unit_case": "adjust_case",
            "time_to_day": "has_time AND observed IS NOT NULL",
            "observation_before_birth": "observed < dob",
            "observation_after_recorded_death": "observed > dod",
            "hba1c_percent_outside_0_to_100": (
                "code='4548-4' AND units='%' AND converted NOT BETWEEN 0 AND 100"
            ),
        },
    )
    con.execute("""
        CREATE TABLE observations AS
        SELECT pid, code, observed+delta AS day,
               CASE WHEN kind='numeric' THEN converted END AS value_num,
               CASE WHEN kind='text' THEN 'category' ELSE canonical END AS unit,
               source_row, sq_ref('encounter',encounter) AS encounter_ref,
               CASE WHEN kind='text' THEN sq_ref('category',category) END AS category_ref
        FROM sq_keep
    """)
    con.execute("DROP TABLE sq_units")
    return result


def ingest(con: duckdb.DuckDBPyConnection, folder: Path, secret: bytes, shift: bool = True) -> dict:
    """Populate a fresh database atomically. The returned report is operator-only."""
    if not secret:
        raise IngestionError("Study secret required.")

    @functools.lru_cache(maxsize=131072)
    def keyed(domain: str, raw: str) -> str:
        return pseudonym(secret, domain, raw)

    def displacement(raw: str) -> int:
        return shift_days(secret, raw)

    phases = {
        "patients": lambda c: _patients(c, shift),
        "conditions": _conditions,
        "medications": _medications,
        "observations": _observations,
    }
    files = {}
    con.execute("SET preserve_insertion_order=true")
    con.execute("SET max_temp_directory_size='0B'")
    con.create_function("sq_ref", keyed, ["VARCHAR", "VARCHAR"], "VARCHAR")
    con.create_function("sq_shift", displacement, ["VARCHAR"], "INTEGER")
    role = "database"
    try:
        con.execute("BEGIN")
        con.execute("""
            CREATE TABLE audit (
                source VARCHAR, source_row BIGINT, disposition VARCHAR,
                representative BIGINT, reasons VARCHAR[]
            )
        """)
        for role, process in phases.items():
            start = time.perf_counter()
            path = Path(folder) / f"{role}.csv"
            if path.is_symlink() or not path.is_file():
                raise IngestionError(f"{role}: expected a regular source file.")
            _scan(con, path, role)
            stats = process(con)
            # DuckDB can represent years outside the ISO and Python date range.
            outside = " OR ".join(
                f"year({field}) NOT BETWEEN 1 AND 9999" for field in _DATE_FIELDS[role]
            )
            facts, overflow = con.execute(
                f"SELECT count(*), count(*) FILTER (WHERE {outside}) FROM {role}"
            ).fetchone()
            if overflow:
                raise IngestionError(f"{role}: date outside supported calendar.")
            stats["facts"] = facts
            if role == "medications":
                retained = con.execute(
                    "SELECT count(DISTINCT source_row) FROM medications"
                ).fetchone()[0]
            else:
                retained = stats["facts"]
            if retained != stats["retained"]:
                raise IngestionError(f"{role}: incomplete materialization.")
            # These two counters refer to retained source rows, even for
            # multi-ingredient prescriptions that create several facts.
            stats["rules"]["patient_key_replaced"] = retained
            dated = retained
            if role == "conditions":
                dated = con.execute(
                    "SELECT count(*) FROM conditions WHERE start_day IS NOT NULL OR stop_day IS NOT NULL"
                ).fetchone()[0]
            stats["rules"]["date_shift_applied"] = dated if shift else 0
            con.execute("DROP VIEW sq_keep")
            for table in ("sq_decisions", "sq_check"):
                con.execute(f"DROP TABLE {table}")
            stats["seconds"] = round(time.perf_counter() - start, 6)
            files[role] = stats
        con.execute("DROP TABLE sq_people")
        con.execute("COMMIT")
    except Exception as exc:
        con.execute("ROLLBACK")
        if isinstance(exc, IngestionError):
            raise
        raise IngestionError(f"{role}: invalid CSV or failed import. Nothing published.") from None
    finally:
        con.remove_function("sq_ref")
        con.remove_function("sq_shift")
        keyed.cache_clear()
    return {"files": files, "balanced": True, "date_shift": shift}
