"""P03, P04, P07–P09. All tests use the actual local HTTP contract."""

import json
import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from secondquery.api import create_app
from secondquery.query import OFFICIAL, Question
from secondquery.study import prepare

PATH = "/api/count"
PRIMARY = OFFICIAL.model_dump(exclude_none=True)
LOCAL = "http://127.0.0.1"


@pytest.fixture
def client(sample, tmp_path):
    with closing(prepare(sample, tmp_path / "local")) as study:
        with TestClient(create_app(study, sample), base_url=LOCAL) as test:
            yield test


def test_p03_reject_unsafe_language_before_evaluation(client):
    for field in ("patient", "name", "sql", "birthdate", "filename", "encounter", "user"):
        payload = {**PRIMARY, field: "private-marker"}
        response = client.post(PATH, json=payload)
        assert (response.status_code, response.json()) == (400, {"status": "invalid"})
    for payload in (
        {},
        [],
        None,
        {"diagnosis": "44054006 OR 1=1"},
        {"drug": "unmapped"},
        {"diagnosis": "44054006", "after": True},
        {"min_age": 18},
        {**PRIMARY, "min_age": True},
        {**PRIMARY, "max_days": 0},
        {**PRIMARY, "threshold": "NaN"},
        {**PRIMARY, "threshold": "5.70000000001"},
        {**PRIMARY, "op": "gt; DROP TABLE patients"},
        {**PRIMARY, "unit": "mg/dL"},
    ):
        response = client.post(PATH, json=payload)
        assert (response.status_code, response.json()) == (400, {"status": "invalid"})
    for raw in (
        b'{"threshold":4,"threshold":5.7}',
        b'{"drug":"metformin","drug":"metformin"}',
        b"\xff",
        b"[",
        b"[" * 1000 + b"]" * 1000,
        b" " * 2049,
        b'{"diagnosis":NaN}',
    ):
        response = client.post(PATH, content=raw, headers={"Content-Type": "application/json"})
        assert (response.status_code, response.json()) == (400, {"status": "invalid"})
    assert client.post(PATH, content=json.dumps(PRIMARY)).status_code == 400
    assert client.post(PATH + "?pid=private", json=PRIMARY).status_code == 400
    assert client.post("/api/demo", json={"reset": True}).status_code == 400


def test_p04_p07_repeat_alternate_session_and_demo(client):
    first = client.post(PATH, json=PRIMARY).json()
    assert first["count"] == 20
    repeat = dict(reversed(list(PRIMARY.items())))
    repeat["drug"] = " METFORMIN "
    repeat["threshold"] = 5.70
    assert client.post(PATH, json=repeat).json() == first
    demo = client.post("/api/demo", json={}).json()
    assert demo["verified"] and len(demo["faults"]) == 4
    assert demo["steps"][1] == {"status": "withheld"}
    assert all(case["passed"] for case in demo["faults"])
    with TestClient(client.app, base_url="http://localhost") as other:
        follow = other.post(PATH, json={**PRIMARY, "threshold": "6"})
        assert follow.json() == {"status": "withheld"}
        assert follow.content == other.post(PATH, json={**PRIMARY, "threshold": "9"}).content
        assert other.post(PATH, json={**PRIMARY, "threshold": "7"}).json()["count"] == 10


def test_p08_no_export_or_cross_site(client):
    study = client.get("/api/study")
    assert study.status_code == 200
    assert set(study.json()) == {"checks", "question", "minimum", "catalog"}
    assert study.headers["cache-control"] == "no-store"
    assert "frame-ancestors 'none'" in study.headers["content-security-policy"]
    assert "access-control-allow-origin" not in study.headers
    for lab in study.json()["catalog"]["labs"]:
        Question(lab=lab["code"], unit=lab["unit"], threshold=1, op="gt")
    for path in (
        "/docs",
        "/openapi.json",
        "/api/patients",
        "/api/audit",
        "/api/history",
        "/static/identity.key",
        "/static/%2e%2e/ingest.py",
        "/.env",
        "/receipt.json",
    ):
        assert client.get(path).status_code == 404
    assert client.get(PATH).status_code == 405
    for headers in (
        {"Origin": "https://example.invalid"},
        {"Host": "example.invalid"},
        {"Sec-Fetch-Site": "cross-site"},
    ):
        assert client.post(PATH, json=PRIMARY, headers=headers).status_code == 400
    assert client.post(PATH, json=PRIMARY, headers={"Origin": LOCAL}).status_code == 200


def test_p08_sanitized_unavailable(client, tmp_path):
    with closing(sqlite3.connect(tmp_path / "local/history.sqlite")) as db, db:
        db.execute("UPDATE history SET mac = ?", (b"private-marker",))
    response = client.post(PATH, json=PRIMARY)
    assert (response.status_code, response.json()) == (503, {"status": "unavailable"})


def test_p09_all_predicates_same_gate(client):
    lab = {"lab": "4548-4", "threshold": "5.7", "unit": "%", "op": "gt"}
    for payload, expected in [
        ({"diagnosis": "44054006"}, 40),
        ({"drug": "metformin"}, 40),
        (lab, 20),
        (PRIMARY, 20),
        ({**PRIMARY, "max_days": 90}, 20),
        ({**lab, "op": "lte"}, 20),
        ({**lab, "op": "gte", "threshold": 8}, 10),
        ({**lab, "op": "eq", "threshold": 8}, 10),
    ]:
        result = client.post(PATH, json=payload).json()
        assert result["count"] == expected
        assert set(result) == {"count", "receipt", "status", "definition"}
    for data in (
        {"diagnosis": "123456"},
        {"drug": "sitagliptin"},
        {**lab, "threshold": 6},
        {**lab, "op": "lt", "threshold": 5},
    ):
        assert client.post(PATH, json=data).json() == {"status": "withheld"}


def test_uncertain_drug_only_blocks_affected_question(sample, tmp_path):
    path = sample / "medications.csv"
    import csv

    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        row = next(reader)
    with path.open("a", encoding="utf-8", newline="") as f:
        csv.DictWriter(f, fieldnames=list(row)).writerow(dict(row, START="2020-02-31"))
    with closing(prepare(sample, tmp_path / "state")) as study:
        assert study.count(OFFICIAL) == {"status": "withheld"}
        assert study.count(Question(diagnosis="44054006"))["count"] == 40
