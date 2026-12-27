"""P01–P07. Exercise the history gate independently of SQL and HTTP."""

import random
import secrets
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest

from secondquery.ingest import pseudonym
from secondquery.ledger import IntegrityError, Ledger, initialize, refine

DENIED = {"status": "withheld"}


def group(start, end):
    """Ordinals for set algebra only, no clinical input."""
    return {str(i) for i in range(start, end)}


def make_ledger(tmp_path, size=40):
    key = secrets.token_bytes(32)
    db = tmp_path / "ledger.sqlite"
    initialize(db, key)
    return Ledger(db, key, "first", group(0, size))


def reopen(ledger):
    return Ledger(ledger.path, ledger.secret, ledger.snapshot, set(ledger.people))


def test_p01_separate_domains_and_secrets():
    key = secrets.token_bytes(32)
    x = pseudonym(key, "patient", "example")
    assert x == pseudonym(key, "patient", "example")
    assert x != pseudonym(key, "encounter", "example")
    assert x != pseudonym(secrets.token_bytes(32), "patient", "example")


@pytest.mark.parametrize("size", [0, 1, 9, 10, 11, 30, 31, 39, 40])
def test_p02_boundaries(tmp_path, size):
    result = make_ledger(tmp_path).release(group(0, size), "query")
    if size in (10, 11, 30, 40):
        assert result["status"] == "released" and result["count"] == size
    else:
        assert result == DENIED


def test_p04_refusal_does_not_change_history(tmp_path):
    ledger = make_ledger(tmp_path)
    first = ledger.release(group(0, 20), "first")
    assert first["count"] == 20
    assert ledger.release(group(0, 19), "second") == DENIED
    assert ledger.release(group(0, 20), "first") == first
    assert reopen(ledger).release(group(0, 10), "third")["count"] == 10


def test_p05_pairwise_is_insufficient(tmp_path):
    first = group(40, 80)
    second = group(20, 40) | group(60, 80)
    third = group(0, 1) | group(20, 39) | group(40, 59) | group(60, 61)
    for previous in (first, second):
        assert len(previous & third) == len(previous - third) == 20
        assert len(third - previous) == len(group(0, 80) - third - previous) == 20
    ledger = make_ledger(tmp_path, 80)
    assert ledger.release(first, "one")["count"] == 40
    assert ledger.release(second, "two")["count"] == 40
    assert ledger.release(third, "three") == DENIED


def test_p06_concurrent_independent_connections(tmp_path):
    ledger = make_ledger(tmp_path)
    barrier = threading.Barrier(2)

    def commit(n):
        other = reopen(ledger)
        barrier.wait(timeout=10)
        return other.release(group(0, n), "request")

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(commit, (19, 20)))
    assert sorted(r["status"] for r in results) == ["released", "withheld"]
    for n, result in zip((19, 20), results, strict=True):
        assert reopen(ledger).release(group(0, n), "request") == result


def test_p07_failed_commit_rolls_back(tmp_path, monkeypatch):
    ledger = make_ledger(tmp_path)
    original = ledger._open

    def broken():
        db = original()
        db.set_authorizer(
            lambda action, arg, *_: (
                sqlite3.SQLITE_DENY
                if action == sqlite3.SQLITE_TRANSACTION and arg == "COMMIT"
                else sqlite3.SQLITE_OK
            )
        )
        return db

    monkeypatch.setattr(ledger, "_open", broken)
    with pytest.raises(sqlite3.DatabaseError):
        ledger.release(group(0, 20), "first")
    assert reopen(ledger).release(group(0, 19), "second")["count"] == 19


def test_p07_missing_damaged_overlapping_and_wrong_key(tmp_path):
    ledger = make_ledger(tmp_path)
    with pytest.raises(IntegrityError):
        Ledger(ledger.path, secrets.token_bytes(32), "first", set(ledger.people))
    with pytest.raises(IntegrityError):
        Ledger(ledger.path, ledger.secret, "other", group(39, 80))
    with pytest.raises(IntegrityError):
        ledger.release(group(0, 41), "unknown")
    with closing(sqlite3.connect(ledger.path)) as db, db:
        db.execute("UPDATE history SET cells=?", (b"[]",))
    with pytest.raises(IntegrityError):
        ledger.release(group(0, 20), "first")
    ledger.path.unlink()
    with pytest.raises(sqlite3.OperationalError):
        ledger.release(group(0, 20), "first")
    assert not ledger.path.exists()


def test_index_loss_does_not_enable_fresh_history(tmp_path):
    ledger = make_ledger(tmp_path)
    with closing(sqlite3.connect(ledger.path)) as db, db:
        db.execute("DELETE FROM people WHERE pid='39'")
    with pytest.raises(IntegrityError):
        Ledger(ledger.path, ledger.secret, "overlap", group(39, 80))


def test_partition_matches_membership_vectors():
    """Independently reconstruct cells from prior answers, including complements."""
    rng = random.Random(12026)
    universe = group(0, 120)
    for _ in range(50):
        cells = [sorted(universe)]
        history = []
        for _ in range(20):
            proposed = {str(i) for i in range(120) if rng.randrange(2)}
            sizes = {}
            for person in universe:
                bits = tuple(person in q for q in [*history, proposed])
                sizes[bits] = sizes.get(bits, 0) + 1
            result = refine(cells, proposed)
            assert (result is not None) == (len(proposed) >= 10 and min(sizes.values()) >= 10)
            if result is not None:
                cells = result
                history.append(proposed)
