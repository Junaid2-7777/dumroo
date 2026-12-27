"""R02. Keep the follow-up window inclusive at both ends."""

import csv
from contextlib import closing
from datetime import date, timedelta

from fastapi.testclient import TestClient

from secondquery.api import create_app
from secondquery.query import OFFICIAL
from secondquery.study import prepare


def test_interval_boundary_and_release_history(tmp_path, sample):
    path = sample / "observations.csv"
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    # Twenty people qualify on a later day. Split those equally across the inside
    # and outside edges of [30, 90]. Other measurements remain below threshold.
    for i, row in enumerate(rows):
        anchor = date.fromisoformat(row["DATE"][:10]) - timedelta(days=1)
        day = (29, 30, 90, 91)[i % 4]
        row["DATE"] = (anchor + timedelta(days=day)).isoformat()
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    with closing(prepare(sample, tmp_path / "state")) as study:
        with TestClient(create_app(study, sample), base_url="http://localhost") as client:

            def ask(**changes):
                body = {**OFFICIAL.model_dump(exclude_none=True), **changes}
                return client.post("/api/count", json=body).json()

            assert ask()["count"] == 20
            result = ask(min_days=30, max_days=90)
            assert result["count"] == 10 and "30–90" in result["definition"]
            assert ask(min_days=30, max_days=89) == {"status": "withheld"}
            assert ask(min_days=30) == {"status": "withheld"}
            for bad in (
                {"min_days": 0},
                {"min_days": 91, "max_days": 90},
                {"min_days": 1, "after": False},
            ):
                assert ask(**bad) == {"status": "invalid"}
