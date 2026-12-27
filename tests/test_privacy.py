"""P01–P07. Exercise the history gate independently of SQL and HTTP."""

import hmac
import multiprocessing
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
    # Failed commits must not advance the live handle's remembered partition.
    monkeypatch.setattr(ledger, "_open", original)
    assert ledger.release(group(0, 19), "second")["count"] == 19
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


@pytest.mark.parametrize("additional_study", [False, True])
def test_p07_loss_of_partition_and_all_its_index_entries(tmp_path, additional_study):
    ledger = make_ledger(tmp_path)
    ledger.release(group(0, 20), "first")
    if additional_study:
        other = Ledger(ledger.path, ledger.secret, "other", group(40, 80))
        other.release(group(40, 60), "other")
    with closing(sqlite3.connect(ledger.path)) as db, db:
        db.execute("DELETE FROM people WHERE snapshot='first'")
        db.execute("DELETE FROM history WHERE snapshot='first'")
    with pytest.raises(IntegrityError):
        reopen(ledger)
    if additional_study:
        with pytest.raises(IntegrityError):
            other.release(group(40, 60), "repeat")


def test_p07_restoring_only_an_earlier_authentic_partition_fails(tmp_path):
    ledger = make_ledger(tmp_path)
    with closing(sqlite3.connect(ledger.path)) as db:
        saved = db.execute("SELECT cells, mac FROM history").fetchone()
    assert ledger.release(group(0, 20), "first")["status"] == "released"
    with closing(sqlite3.connect(ledger.path)) as db, db:
        db.execute("UPDATE history SET cells=?, mac=?", saved)
    with pytest.raises(IntegrityError):
        ledger.release(group(0, 19), "nested")
    with pytest.raises(IntegrityError):
        reopen(ledger)


@pytest.mark.parametrize(
    "damage",
    [
        "DELETE FROM config",
        "INSERT INTO config SELECT binding FROM config",
        "UPDATE config SET binding=x'00'",
        "UPDATE config SET binding='damaged'",
        "DELETE FROM people WHERE pid='39'",
        "PRAGMA user_version=99",
    ],
)
def test_p07_live_handles_revalidate_workspace(tmp_path, damage):
    ledger = make_ledger(tmp_path)
    with closing(sqlite3.connect(ledger.path)) as db, db:
        db.execute(damage)
    with pytest.raises(IntegrityError):
        ledger.release(group(0, 20), "first")
    with pytest.raises(IntegrityError):
        reopen(ledger)


def legacy_binding(ledger):
    # Exact bytes produced by the first on-disk format.
    return hmac.digest(ledger.secret, b"partition-v1/binding/", "sha256")


def test_p07_legacy_upgrade_keeps_decisions_and_is_transactional(tmp_path):
    ledger = make_ledger(tmp_path)
    receipt = ledger.release(group(0, 20), "first")
    with closing(sqlite3.connect(ledger.path)) as db, db:
        db.execute("PRAGMA user_version=0")
        db.execute("UPDATE config SET binding=?", (legacy_binding(ledger),))
    # An overlapping refresh must roll back both enrollment and any upgrade.
    with pytest.raises(IntegrityError):
        Ledger(ledger.path, ledger.secret, "overlap", group(39, 80))
    with closing(sqlite3.connect(ledger.path)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 0
        assert db.execute("SELECT binding FROM config").fetchone()[0] == legacy_binding(ledger)
    upgraded = reopen(ledger)
    assert upgraded.release(group(0, 19), "nested") == DENIED
    assert upgraded.release(group(0, 20), "first") == receipt
    with closing(sqlite3.connect(ledger.path)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 1
        assert db.execute("SELECT binding FROM config").fetchone()[0] != legacy_binding(ledger)


def test_p07_new_registry_never_falls_back_to_legacy_binding(tmp_path):
    ledger = make_ledger(tmp_path)
    with closing(sqlite3.connect(ledger.path)) as db, db:
        db.execute("UPDATE config SET binding=?", (legacy_binding(ledger),))
    with pytest.raises(IntegrityError):
        reopen(ledger)


def test_p07_legacy_upgrade_rejects_corruption_without_sealing_it(tmp_path):
    ledger = make_ledger(tmp_path)
    with closing(sqlite3.connect(ledger.path)) as db, db:
        db.execute("PRAGMA user_version=0")
        db.execute("UPDATE config SET binding=?", (legacy_binding(ledger),))
        db.execute("DELETE FROM people WHERE pid='39'")
    with pytest.raises(IntegrityError):
        reopen(ledger)
    with closing(sqlite3.connect(ledger.path)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 0
        assert db.execute("SELECT binding FROM config").fetchone()[0] == legacy_binding(ledger)


@pytest.mark.parametrize("legacy", [True, False])
def test_p07_failed_seal_rolls_back_prior_writes_and_allows_retry(tmp_path, monkeypatch, legacy):
    ledger = make_ledger(tmp_path)
    if legacy:
        with closing(sqlite3.connect(ledger.path)) as db, db:
            db.execute("PRAGMA user_version=0")
            db.execute("UPDATE config SET binding=?", (legacy_binding(ledger),))
    original = Ledger._open

    def deny_seal(self):
        db = original(self)
        db.set_authorizer(
            lambda action, table, *_: (
                sqlite3.SQLITE_DENY
                if action == sqlite3.SQLITE_UPDATE and table == "config"
                else sqlite3.SQLITE_OK
            )
        )
        return db

    with monkeypatch.context() as patch:
        patch.setattr(Ledger, "_open", deny_seal)
        with pytest.raises(sqlite3.DatabaseError):
            if legacy:
                Ledger(ledger.path, ledger.secret, "new", group(40, 80))
            else:
                ledger.release(group(0, 20), "first")
    with closing(sqlite3.connect(ledger.path)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == (0 if legacy else 1)
        assert db.execute("SELECT count(*) FROM history").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM people").fetchone()[0] == len(ledger.people)
    # A partial first release would forbid this request, or break verification.
    assert reopen(ledger).release(group(0, 19), "retry")["status"] == "released"


def test_p07_complete_rollback_requires_an_external_trust_anchor(tmp_path):
    """Document the limit. A coherent, authentic older file still verifies."""
    ledger = make_ledger(tmp_path)
    backup = ledger.path.read_bytes()  # No open connections or WAL in this isolated test.
    assert ledger.release(group(0, 20), "first")["status"] == "released"
    assert ledger.release(group(0, 19), "nested") == DENIED
    ledger.path.write_bytes(backup)
    assert reopen(ledger).release(group(0, 19), "nested")["status"] == "released"


def _process_request(path, secret, n, barrier, answers):
    ledger = Ledger(path, secret, "first", group(0, 40))
    barrier.wait(timeout=15)
    answers.put((n, ledger.release(group(0, n), "request")["status"]))


def test_p06_concurrent_processes_share_the_committed_history(tmp_path):
    ledger = make_ledger(tmp_path)
    context = multiprocessing.get_context("spawn")
    barrier = context.Barrier(2)
    with closing(context.Queue()) as answers:
        workers = [
            context.Process(
                target=_process_request, args=(ledger.path, ledger.secret, n, barrier, answers)
            )
            for n in (19, 20)
        ]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=30)
        assert all(worker.exitcode == 0 for worker in workers)
        decisions = dict(answers.get(timeout=5) for _ in workers)
    assert sorted(decisions.values()) == ["released", "withheld"]
    for n, status in decisions.items():
        assert reopen(ledger).release(group(0, n), "request")["status"] == status


def test_p06_concurrent_overlapping_enrollments_have_one_winner(tmp_path):
    ledger = make_ledger(tmp_path)
    receipt = ledger.release(group(0, 20), "first")
    start = threading.Barrier(2)

    def enroll(name):
        start.wait(timeout=10)
        try:
            return Ledger(ledger.path, ledger.secret, name, group(40, 80))
        except IntegrityError:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        winners = [x for x in pool.map(enroll, ("a", "b")) if x is not None]
    assert len(winners) == 1
    assert winners[0].release(group(40, 60), "other")["status"] == "released"
    assert reopen(ledger).release(group(0, 20), "first") == receipt
    assert ledger.release(group(0, 19), "nested") == DENIED


def test_p06_busy_writer_can_retry_without_losing_prior_releases(tmp_path, monkeypatch):
    ledger = make_ledger(tmp_path)
    ledger.release(group(0, 20), "first")
    original = ledger._open

    def no_wait():
        db = original()
        db.execute("PRAGMA busy_timeout=0")
        return db

    monkeypatch.setattr(ledger, "_open", no_wait)
    with closing(sqlite3.connect(ledger.path)) as blocker:
        blocker.execute("BEGIN IMMEDIATE")
        with pytest.raises(sqlite3.OperationalError):
            ledger.release(group(0, 10), "split")
    assert ledger.release(group(0, 19), "nested") == DENIED
    assert ledger.release(group(0, 10), "split")["status"] == "released"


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
