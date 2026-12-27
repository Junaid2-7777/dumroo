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
import threading
from collections.abc import Callable, Iterable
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


def _binding(db: sqlite3.Connection, secret: bytes) -> bytes:
    """Authenticate the complete list, including deletions and stale row replacements."""
    entries = db.execute("SELECT snapshot, hex(mac) FROM history ORDER BY snapshot").fetchall()
    payload = json.dumps(entries, separators=(",", ":")).encode()
    return hmac.digest(secret, b"secondquery/registry/v1\0" + payload, "sha256")


def _seal(db: sqlite3.Connection, secret: bytes) -> None:
    if db.execute("UPDATE config SET binding=?", (_binding(db, secret),)).rowcount != 1:
        raise IntegrityError("Missing or ambiguous registry binding")


def initialize(path: Path, secret: bytes) -> None:
    """Called once in a new, private workspace. Missing state is never re-created here."""
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE config (binding BLOB NOT NULL)")
        db.execute("""CREATE TABLE history (
            snapshot TEXT PRIMARY KEY, cells BLOB NOT NULL, mac BLOB NOT NULL
        )""")
        db.execute("""CREATE TABLE people (
            pid TEXT PRIMARY KEY, snapshot TEXT NOT NULL REFERENCES history
        )""")
        db.execute("INSERT INTO config VALUES (?)", (_binding(db, secret),))
        db.execute("PRAGMA user_version=1")


def _people(cells: Cells) -> Iterable[str]:
    for cell in cells:
        yield from cell


def _membership(cells: Cells) -> dict[str, int]:
    """Live witness for this handle. A new cell may split an old one, never merge two."""
    return {person: number for number, cell in enumerate(cells) for person in cell}


class Ledger:
    """One durable partition per disjoint study, shared by all users of this workspace."""

    def __init__(
        self,
        path: Path,
        secret: bytes,
        snapshot: str,
        people: set[str],
        *,
        publish: Callable[[], None] | None = None,
    ):
        self.path = path
        self.secret = secret
        self.snapshot = snapshot
        self.people = frozenset(people)
        self._decision_lock = threading.Lock()
        with closing(self._open()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            current, legacy = self._verify(db, allow_legacy=True)
            enrolling = current is None
            if enrolling:
                # Never start another release history for an overlapping population.
                current = [sorted(self.people)] if self.people else []
                self._save(db, current, create=True)
                try:
                    db.executemany(
                        "INSERT INTO people VALUES (?,?)",
                        ((person, snapshot) for person in self.people),
                    )
                except sqlite3.IntegrityError as exc:
                    raise IntegrityError("Overlapping snapshot requires review") from exc
            if legacy:
                db.execute("PRAGMA user_version=1")
            if legacy or enrolling:
                _seal(db, secret)
            if publish is not None:
                # A failed file replacement must not reserve this population.
                # No reader is returned until the SQLite commit also succeeds.
                publish()
        self._witness = _membership(current)

    def _open(self) -> sqlite3.Connection:
        # mode=rw fails on lost history. No accidental empty reinitialization.
        db = sqlite3.connect(self.path.resolve().as_uri() + "?mode=rw", uri=True, timeout=10)
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def _verify(
        self, db: sqlite3.Connection, *, allow_legacy: bool = False
    ) -> tuple[Cells | None, bool]:
        """Verify inside the writer transaction, including already-open workbenches."""
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version == 1:
            expected = _binding(db, self.secret)
        elif version == 0 and allow_legacy:
            # Only initial enrollment can upgrade an original-format workspace.
            # Never retry a failed current binding with the weaker legacy check.
            expected = _signature(self.secret, "binding", b"")
        else:
            raise IntegrityError("Unrecognized release history format")
        bindings = db.execute("SELECT binding FROM config").fetchmany(2)
        if (
            len(bindings) != 1
            or not isinstance(bindings[0][0], bytes)
            or not hmac.compare_digest(bindings[0][0], expected)
        ):
            raise IntegrityError("Unverified study registry")

        # Reconcile every index entry with exactly one member of a signed partition.
        indexed = set(db.execute("SELECT pid, snapshot FROM people"))
        current = None
        for prior, record, signature in db.execute("SELECT snapshot, cells, mac FROM history"):
            if (
                not isinstance(prior, str)
                or not isinstance(record, bytes)
                or not isinstance(signature, bytes)
                or not hmac.compare_digest(signature, _signature(self.secret, prior, record))
            ):
                raise IntegrityError("Unverified release state")
            cells = json.loads(record)
            for person in _people(cells):
                if (person, prior) not in indexed:
                    raise IntegrityError("Missing person in study index")
                indexed.remove((person, prior))
            if prior == self.snapshot:
                if set(_people(cells)) != self.people:
                    raise IntegrityError("Inconsistent study population")
                current = cells
        if indexed:
            raise IntegrityError("Unexpected study index entry")
        return current, version == 0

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

    def _commit_decision(self, selected: set[str]) -> bool:
        """Called under the handle lock, which extends through updating the witness."""
        with closing(self._open()) as db, db:
            # Hold the writer lock from the first read through the durable commit.
            # This also orders different processes sharing the same privacy file.
            db.execute("BEGIN IMMEDIATE")
            previous, _ = self._verify(db)
            if previous is None:
                raise IntegrityError("Missing study history")
            # Other writers may have committed further refinements. Verify actual
            # membership, since an incompatible copy may have the same cell count.
            if any(len({self._witness[p] for p in cell}) != 1 for cell in previous):
                raise IntegrityError("History contradicts a previously observed release")
            updated = refine(previous, selected)
            if updated is not None and updated != previous:
                self._save(db, updated)
                _seal(db, self.secret)
        # A denied request may have observed a new refinement by a different
        # writer. Remember that committed history too, but never a failed commit.
        self._witness = _membership(previous if updated is None else updated)
        return updated is not None

    def release(
        self, selected: set[str], definition: str, *, custom_code: str | None = None
    ) -> dict:
        if not selected.issubset(self.people):
            raise IntegrityError("Unknown study membership")
        with self._decision_lock:
            if not self._commit_decision(selected):
                return {"status": "withheld"}
        # Return only after commit. This reference names a definition, never a person.
        if custom_code is None:
            digest = hashlib.sha256(f"{POLICY}/{definition}".encode()).hexdigest()
        else:
            # Different custom terms share a neutral label. Separate their receipts
            # locally without publishing a dictionary-checkable hash of the code.
            label = f"secondquery/receipt/v1/{POLICY}/{custom_code}/{definition}".encode()
            digest = hmac.digest(self.secret, label, "sha256").hex()
        return {
            "status": "released",
            "count": len(selected),
            "definition": definition,
            "receipt": "SQ-" + digest[:8].upper(),
        }
