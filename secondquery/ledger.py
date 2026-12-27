"""History-aware exact releases. The ledger is private, never a research API.

A cell contains people who match precisely the same previously released
questions. A new answer is safe under this limited rule only if it makes no
nonempty cell smaller than the floor. Refusals can themselves be informative.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from pathlib import Path

MINIMUM = 10
POLICY = "partition-v1"
Cells = list[list[str]]


class IntegrityError(RuntimeError):
    """State could not be trusted. A count must not be returned."""


def refine(cells: Cells, selected: set[str]) -> Cells | None:
    """Return the new partition or withhold. Empty selections are suppressed too."""
    if len(selected) < MINIMUM:
        return None
    result = []
    for cell in cells:
        inside, outside = [], []
        for person in cell:
            (inside if person in selected else outside).append(person)
        for group in (outside, inside):
            if group:
                if len(group) < MINIMUM:
                    return None
                result.append(group)
    return result


def _signature(secret: bytes, snapshot: str, record: bytes) -> bytes:
    return hmac.digest(secret, f"{POLICY}/{snapshot}/".encode() + record, "sha256")


def initialize(path: Path, secret: bytes) -> None:
    """Called once in a new, private workspace. Missing state is never re-created here."""
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE config (binding BLOB NOT NULL)")
        db.execute("INSERT INTO config VALUES (?)", (_signature(secret, "binding", b""),))
        db.execute("""CREATE TABLE history (
            snapshot TEXT PRIMARY KEY, cells BLOB NOT NULL, mac BLOB NOT NULL
        )""")
        db.execute("""CREATE TABLE people (
            pid TEXT PRIMARY KEY, snapshot TEXT NOT NULL REFERENCES history
        )""")


def _people(cells: Cells) -> Iterable[str]:
    for cell in cells:
        yield from cell


class Ledger:
    """One durable partition per disjoint study, shared by all users of this workspace."""

    def __init__(self, path: Path, secret: bytes, snapshot: str, people: set[str]):
        self.path = path
        self.secret = secret
        self.snapshot = snapshot
        self.people = frozenset(people)
        with closing(self._open()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            bound = db.execute("SELECT binding FROM config").fetchone()
            if not bound or not hmac.compare_digest(bound[0], _signature(secret, "binding", b"")):
                raise IntegrityError("Wrong study key")
            # Before trusting the overlap index, reconcile it against every signed
            # population. Losing a single index entry must not create a fresh history.
            indexed = set(db.execute("SELECT pid, snapshot FROM people"))
            for prior, record, signature in db.execute("SELECT snapshot, cells, mac FROM history"):
                if not hmac.compare_digest(signature, _signature(secret, prior, record)):
                    raise IntegrityError("Unverified release state")
                for person in _people(json.loads(record)):
                    if (person, prior) not in indexed:
                        raise IntegrityError("Missing person in study index")
                    indexed.remove((person, prior))
            if indexed:
                raise IntegrityError("Unexpected study index entry")
            known = db.execute("SELECT 1 FROM history WHERE snapshot=?", (snapshot,)).fetchone()
            if known:
                self._load(db)
                return
            # A new release history for overlapping subjects could leak changes.
            # Treat such a refresh as an operator review, never as a fresh start.
            self._save(db, [sorted(people)] if people else [], create=True)
            try:
                db.executemany(
                    "INSERT INTO people VALUES (?,?)", ((person, snapshot) for person in people)
                )
            except sqlite3.IntegrityError as exc:
                raise IntegrityError("Overlapping snapshot requires review") from exc

    def _open(self) -> sqlite3.Connection:
        # mode=rw fails on lost history. No accidental empty reinitialization.
        db = sqlite3.connect(self.path.resolve().as_uri() + "?mode=rw", uri=True, timeout=10)
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def _load(self, db: sqlite3.Connection) -> Cells:
        row = db.execute(
            "SELECT cells, mac FROM history WHERE snapshot=?", (self.snapshot,)
        ).fetchone()
        if not row or not hmac.compare_digest(
            row[1], _signature(self.secret, self.snapshot, row[0])
        ):
            raise IntegrityError("Unverified release state")
        cells = json.loads(row[0])
        if sum(map(len, cells)) != len(self.people) or set(_people(cells)) != self.people:
            raise IntegrityError("Inconsistent study population")
        return cells

    def _save(self, db: sqlite3.Connection, cells: Cells, *, create: bool = False) -> None:
        record = json.dumps(cells, separators=(",", ":")).encode()
        args = (record, _signature(self.secret, self.snapshot, record), self.snapshot)
        statement = (
            "INSERT INTO history(cells,mac,snapshot) VALUES(?,?,?)"
            if create
            else "UPDATE history SET cells=?, mac=? WHERE snapshot=?"
        )
        if db.execute(statement, args).rowcount != 1:
            raise IntegrityError("Release history unavailable")

    def release(self, selected: set[str], definition: str) -> dict:
        if not selected.issubset(self.people):
            raise IntegrityError("Unknown study membership")
        with closing(self._open()) as db, db:
            # Hold the writer lock from the first read through the durable commit.
            # This also orders different processes sharing the same privacy file.
            db.execute("BEGIN IMMEDIATE")
            previous = self._load(db)
            updated = refine(previous, selected)
            if updated is None:
                return {"status": "withheld"}
            if updated != previous:
                self._save(db, updated)
        # Return only after commit. This reference names a definition, never a person.
        digest = hashlib.sha256(f"{POLICY}/{definition}".encode()).hexdigest()
        return {
            "status": "released",
            "count": len(selected),
            "definition": definition,
            "receipt": "SQ-" + digest[:8].upper(),
        }
