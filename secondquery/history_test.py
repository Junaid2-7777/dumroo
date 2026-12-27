"""A controlled third-question example. No request can choose a dataset or a predicate."""

from __future__ import annotations

import csv
import tempfile
from contextlib import closing
from pathlib import Path

from .fixtures import derive
from .ledger import MINIMUM, refine
from .query import Question, members
from .study import prepare

QUESTIONS = (
    Question(diagnosis="44054006"),
    Question(drug="metformin"),
    Question(lab="4548-4", unit="%", op="gt", threshold="5.7"),
)


def _make_example(source: Path, folder: Path) -> Path:
    """Create a balanced 2×2 table with a third predicate that splits every cell.

    The four groups are (no, no), (no, yes), (yes, no) and (yes, yes).
    The third split cancels in the margins. No source identity or fact is reused.
    """
    derive(source, folder, size=80)
    for role in ("conditions", "medications", "observations"):
        path = folder / f"{role}.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            rows = list(reader)
            columns = {name.strip().upper(): name for name in rows[0]}
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
            writer.writeheader()
            for i, row in enumerate(rows):
                cell, within = divmod(i, 20)
                if role == "conditions" and cell < 2:
                    continue
                if role == "medications" and cell % 2 == 0:
                    continue
                if role == "observations":
                    matches = within < (1 if cell in (0, 3) else 19)
                    row[columns["VALUE"]] = "6" if matches else "5"
                writer.writerow(row)
    return folder


def history_test(source: Path) -> dict:
    """Compare two one-question histories and the actual shared release policy.

    Pairwise checks return booleans only. The third count is never serialized.
    """
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        folder = _make_example(source, root / "derived")
        with closing(prepare(folder, root / "state")) as study:
            groups = [members(study.con, q) for q in QUESTIONS]
            start = [sorted(study.ledger.people)]
            pairwise = []
            for prior in groups[:2]:
                first = refine(start, prior)
                pairwise.append(first is not None and refine(first, groups[2]) is not None)
            steps = [study.count(q) for q in QUESTIONS]
            verified = (
                all(pairwise)
                and all(s.get("status") == "released" and s.get("count") == 40 for s in steps[:2])
                and steps[2] == {"status": "withheld"}
            )
            return {"verified": verified, "steps": steps, "pairwise": pairwise, "minimum": MINIMUM}
