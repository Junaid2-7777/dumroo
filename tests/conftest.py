"""Safe pytest receipts. Never persist reprs, parameters or captured output."""

import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from secondquery.fixtures import derive

_results = {}
_started = time.perf_counter()


@pytest.fixture(scope="session")
def supplied():
    root = Path(os.environ.get("SQ_DATA", ".private/input/coherent-clinical-data-csv"))
    if not root.is_dir():
        pytest.skip("Set SQ_DATA to the local CSV folder.")
    return root


@pytest.fixture
def sample(supplied, tmp_path):
    return derive(supplied, tmp_path / "derived")


def pytest_runtest_logreport(report):
    # Enumerate parameterized cases without storing raw parameter strings.
    case = _results.setdefault(report.nodeid, {"name": report.nodeid.split("[")[0], "stages": {}})
    case["stages"][report.when] = {
        "outcome": report.outcome,
        "seconds": round(report.duration, 6),
    }


def pytest_sessionfinish(session, exitstatus):
    if output := os.getenv("SQ_REPORT"):
        path = Path(output)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "completed": datetime.now(UTC).isoformat(),
            "seconds": round(time.perf_counter() - _started, 4),
            "full": os.getenv("SQ_FULL_TEST") == "1",
            "exit_code": int(exitstatus),
            "collected": session.testscollected,
            "failed": session.testsfailed,
            "passed": sum(
                all(
                    case["stages"].get(step, {}).get("outcome") == "passed"
                    for step in ("setup", "call", "teardown")
                )
                for case in _results.values()
            ),
            "skipped": sum(
                any(stage["outcome"] == "skipped" for stage in case["stages"].values())
                for case in _results.values()
            ),
            "results": list(_results.values()),
        }
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
