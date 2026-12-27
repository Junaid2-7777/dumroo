"""PYTEST_DONT_REWRITE
Judge-facing release regressions. Keep private state and source values out of failures.
"""

import csv
from contextlib import closing
from decimal import localcontext

import pytest
from fastapi.testclient import TestClient

from secondquery import api
from secondquery.fixtures import derive
from secondquery.ledger import IntegrityError, Ledger
from secondquery.query import OFFICIAL, Question, members
from secondquery.study import prepare

LOCAL = "http://127.0.0.1"
PATH = "/api/count"
PRIMARY = OFFICIAL.model_dump(exclude_none=True)
FOLLOW = {**PRIMARY, "threshold": "6"}


def _replace_values(path, field, change):
    """Edit a column on template-derived rows only."""
    assert (path.parent / ".secondquery-derived").is_file()
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        for i, row in enumerate(rows):
            row[field] = change(i, row[field])
            writer.writerow(row)


def test_static_resources_are_explicit_even_when_other_files_exist(monkeypatch, tmp_path):
    with TestClient(api.create_app(None, tmp_path), base_url=LOCAL) as client:
        for asset in api.PUBLIC_ASSETS:
            response = client.get("/static/" + asset)
            assert response.status_code == 200 and response.content
        fake = tmp_path / "static"
        (fake / "work").mkdir(parents=True)
        monkeypatch.setattr(api, "STATIC", fake)
        (fake / "styles.css").write_text("body {}")
        assert client.get("/static/styles.css").text == "body {}"
        for name in ("unlisted.txt", "work/audit.html", "work/identity.key", "other.js"):
            (fake / name).write_text("dummy-private-marker")
            for method in (client.get, client.head):
                response = method("/static/" + name)
                assert response.status_code == 404 and "dummy-private-marker" not in response.text


def test_external_link_only_opens_the_home_page_after_user_navigation(tmp_path):
    activated = {
        "Sec-Fetch-Site": "cross-site",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-User": "?1",
    }
    with TestClient(api.create_app(None, tmp_path), base_url=LOCAL) as client:
        assert client.get("/", headers=activated).status_code == 200
        for path in ("/?patient=forbidden", "/api/study", "/static/app.js"):
            assert client.get(path, headers=activated).status_code == 400
        for path in ("/", PATH, "/api/demo", "/api/history-test"):
            assert client.post(path, headers=activated, json={}).status_code == 400
        for field, value in (
            ("Sec-Fetch-User", "?0"),
            ("Sec-Fetch-Mode", "cors"),
            ("Sec-Fetch-Dest", "iframe"),
        ):
            assert client.get("/", headers={**activated, field: value}).status_code == 400


def test_custom_diagnoses_do_not_echo_input_and_have_distinct_receipts(sample, tmp_path):
    codes = ("123456789", "123456788")
    _replace_values(sample / "conditions.csv", "CODE", lambda i, _: codes[i % 2])
    with (
        closing(prepare(sample, tmp_path / "state")) as study,
        TestClient(api.create_app(study, sample), base_url=LOCAL) as client,
    ):
        receipts = []
        for code in codes:
            payload = {"diagnosis": code}
            response = client.post(PATH, json=payload)
            assert response.status_code == 200 and code not in response.text
            answer = response.json()
            assert answer["count"] == 20
            assert answer["definition"] == "Custom SNOMED diagnosis at any time"
            assert client.post(PATH, json=payload).json() == answer
            receipts.append(answer["receipt"])
        assert len(set(receipts)) == len(codes)


def test_decimal_precision_from_http_to_database(sample, tmp_path):
    _replace_values(
        sample / "observations.csv", "VALUE", lambda i, old: "0.0000000001" if i < 10 else old
    )
    with (
        closing(prepare(sample, tmp_path / "state")) as study,
        TestClient(api.create_app(study, sample), base_url=LOCAL) as client,
    ):

        def post(value):
            body = '{"lab":"4548-4","op":"eq","unit":"%","threshold":' + value + "}"
            return client.post(
                PATH, content=body, headers={"Content-Type": "application/json; charset=UTF-8"}
            )

        expected = post('"0.0000000001"').json()
        assert expected["count"] == 10 and "0.0000000001" in expected["definition"]
        for value in ("0.0000000001", "1e-10"):
            assert post(value).json() == expected
        for value in ("1e-11", "1e14", "1e999999999", "1e-999999999", "NaN", "Infinity"):
            response = post(value)
            assert response.status_code == 400 and response.json() == {"status": "invalid"}
    with localcontext() as context:
        context.prec = 3
        value = "99999999999999.9999999999"
        assert Question(**{**PRIMARY, "threshold": value}).threshold == value


def test_ambiguous_metadata_is_rejected_before_reading_the_study(sample, tmp_path):
    with (
        closing(prepare(sample, tmp_path / "state")) as study,
        TestClient(api.create_app(study, sample), base_url=LOCAL) as client,
    ):
        original = study.ledger.path.read_bytes()
        for headers in (
            [("Origin", LOCAL), ("Origin", "https://example.invalid")],
            [("Sec-Fetch-Site", "same-origin"), ("Sec-Fetch-Site", "cross-site")],
            [("Content-Type", "application/json"), ("Content-Type", "text/plain")],
            [("Content-Type", "application/json; charset=latin1")],
            [("Content-Encoding", "gzip")],
        ):
            response = client.post(PATH, json=PRIMARY, headers=headers)
            assert response.status_code == 400 and response.json() == {"status": "invalid"}
        response = client.get("/api/study?patient=forbidden")
        assert response.status_code == 400 and response.json() == {"status": "invalid"}
        assert original == study.ledger.path.read_bytes()


@pytest.mark.parametrize("incompatible_copy", [False, True])
def test_live_handle_refuses_older_or_differently_split_copy(sample, tmp_path, incompatible_copy):
    with (
        closing(prepare(sample, tmp_path / "state")) as study,
        TestClient(api.create_app(study, sample), base_url=LOCAL) as client,
    ):
        ledger = study.ledger
        earlier = ledger.path.read_bytes()
        primary = client.post(PATH, json=PRIMARY).json()
        assert primary["status"] == "released"
        assert client.post(PATH, json=FOLLOW).json() == {"status": "withheld"}
        latest = ledger.path.read_bytes()
        ledger.path.write_bytes(earlier)
        if incompatible_copy:
            # The old file can still be opened independently. Create a divergent
            # history with the same number of groups as the original release.
            other = Ledger(ledger.path, ledger.secret, ledger.snapshot, set(ledger.people))
            selection = members(study.con, Question(**FOLLOW))
            assert other.release(selection, "different")["status"] == "released"
        response = client.post(PATH, json=FOLLOW)
        assert response.status_code == 503 and response.json() == {"status": "unavailable"}
        ledger.path.write_bytes(latest)
        assert client.post(PATH, json=PRIMARY).json() == primary
        assert client.post(PATH, json=FOLLOW).json() == {"status": "withheld"}


def test_witness_accepts_other_writers_and_remembers_denied_reads(sample, tmp_path):
    with closing(prepare(sample, tmp_path / "state")) as study:
        ledger = study.ledger
        other = Ledger(ledger.path, ledger.secret, ledger.snapshot, set(ledger.people))
        baseline = study.count(OFFICIAL)
        earlier = ledger.path.read_bytes()
        follow = Question(**FOLLOW)
        split = Question(**{**PRIMARY, "threshold": "7"})
        assert other.release(members(study.con, split), split.definition())["count"] == 10
        assert study.count(follow) == {"status": "withheld"}
        after = ledger.path.read_bytes()
        ledger.path.write_bytes(earlier)
        with pytest.raises(IntegrityError):
            study.count(OFFICIAL)
        ledger.path.write_bytes(after)
        assert study.count(OFFICIAL) == baseline


@pytest.mark.parametrize("size", [9, 10, 11])
def test_fresh_population_floor_is_enforced_for_every_predicate(supplied, tmp_path, size):
    sample = derive(supplied, tmp_path / "derived", size=size)
    with (
        closing(prepare(sample, tmp_path / "state")) as study,
        TestClient(api.create_app(study, sample), base_url=LOCAL) as client,
    ):
        for question in (
            PRIMARY,
            {"diagnosis": PRIMARY["diagnosis"]},
            {"drug": PRIMARY["drug"]},
            {k: PRIMARY[k] for k in ("lab", "op", "threshold", "unit")},
        ):
            response = client.post(PATH, json=question)
            assert response.status_code == 200
            if size < 10:
                assert response.content == b'{"status":"withheld"}'
            else:
                assert response.json()["count"] == size
        # At size 11 the new question clears the minimum but its complement fails.
        split = client.post(PATH, json={**PRIMARY, "threshold": "7"})
        if size == 10:
            assert split.json()["count"] == 10
        else:
            assert split.content == b'{"status":"withheld"}'
        empty = {**PRIMARY, "threshold": "9"}
        assert client.post(PATH, json=empty).content == b'{"status":"withheld"}'
