"""P05 in the actual service. No test logs contain private membership or refused counts."""

from contextlib import closing

from fastapi.testclient import TestClient

from secondquery.api import create_app
from secondquery.history_test import QUESTIONS, _make_example, history_test
from secondquery.query import OFFICIAL, Question
from secondquery.study import prepare


def test_compare_to_real_separate_histories(sample, tmp_path):
    folder = _make_example(sample, tmp_path / "counterexample")
    # Check the comparison by actually committing two independent sequences.
    for i, q in enumerate(QUESTIONS[:2]):
        with closing(prepare(folder, tmp_path / f"case-{i}")) as study:
            assert study.count(q)["status"] == "released"
            assert study.count(QUESTIONS[-1])["status"] == "released"
    outcome = history_test(sample)
    assert outcome["verified"] and outcome["pairwise"] == [True, True]
    assert outcome["minimum"] == 10
    assert outcome["steps"][-1] == {"status": "withheld"}


def test_demo_does_not_touch_real_ledger(tmp_path, sample):
    with closing(prepare(sample, tmp_path / "local")) as study:
        with TestClient(create_app(study, sample), base_url="http://127.0.0.1") as client:
            baseline = study.count(OFFICIAL)
            snapshot = study.ledger.path.read_bytes()
            for _ in range(2):
                reply = client.post("/api/history-test", json={})
                assert reply.status_code == 200
                obj = reply.json()
                assert set(obj) == {"steps", "verified", "minimum", "pairwise"}
                assert obj["verified"]
                assert [s["count"] for s in obj["steps"][:2]] == [40, 40]
                assert obj["steps"][2] == {"status": "withheld"}
                assert reply.headers["cache-control"] == "no-store"
            assert snapshot == study.ledger.path.read_bytes()
            assert study.count(OFFICIAL) == baseline
            follow = Question(**{**OFFICIAL.model_dump(), "threshold": "6"})
            assert study.count(follow) == {"status": "withheld"}
            for body in [{"study": "current"}, {"threshold": "6"}, {"reset": True}, []]:
                response = client.post("/api/history-test", json=body)
                assert response.status_code == 400 and response.json() == {"status": "invalid"}
            assert client.get("/api/history-test").status_code == 405
