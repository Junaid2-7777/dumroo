"""Create standalone, presentation-only site assets from approved aggregate outputs.

Run a verified benchmark, CLI demo, tests, both browsers, film, proposal and
tools.verify_practice first. Never link the repository or deploy this checkout.
"""

import argparse
import hashlib
import json
from pathlib import Path

from secondquery.api import PUBLIC_ASSETS
from secondquery.query import LABS
from tools.project_info import encode_info


def read(name):
    return json.loads(Path(name).read_text(encoding="utf-8"))


def approved():
    report = read("reports/benchmark.json")["attempts"][-1]
    assert report["status"] == "passed" and report["unchanged_code"] and report["scratch_removed"]
    study = report["official"]
    assert set(study) == {"status", "count", "definition", "receipt"}
    assert study["status"] == "released" and study["count"] >= 10
    fresh, clone, plain = report["imports"]
    assert all(all(x["reference"].values()) for x in report["imports"])
    assert all(all(x["same_as_fresh"].values()) for x in [clone, plain])
    assert fresh["shifted"] and not plain["shifted"]
    assert all(x["consistent"] for x in report["all_dates"].values())
    rows = fresh["rows"]
    assert set(rows) == {"patients", "conditions", "medications", "observations"}
    for row in rows.values():
        assert set(row) == {"input", "retained", "removed", "rejected", "facts"}
        assert all(type(n) is int and n >= 0 for n in row.values())
        assert row["input"] == row["retained"] + row["removed"] + row["rejected"]
    lab, history = read("reports/demo.json"), read("reports/history-test.json")
    assert lab["verified"] and history["verified"] and all(history["pairwise"])
    assert len(lab["faults"]) == 4 and all(item["passed"] for item in lab["faults"])
    for step in lab["steps"] + history["steps"]:
        assert step == {"status": "withheld"} or (
            set(step) == set(study) and step["status"] == "released" and step["count"] >= 10
        )
    tests = read("reports/tests.json")
    assert tests["full"] and tests["collected"] == tests["passed"] and tests["skipped"] == 0
    chrome, edge = read("reports/browser.json"), read("reports/browser-edge.json")
    assert all(r["passed"] and all(e["passed"] for e in r["events"]) for r in (chrome, edge))
    practice = read("reports/practice.json")["attempts"][-1]
    assert practice["passed"] and practice["unchanged_script"]
    assert (
        practice["script_sha256"]
        == hashlib.sha256(Path("hosted/practice.js").read_bytes()).hexdigest()
    )
    api = fresh["api"]
    assert all(x["decision"] == "released" and x["exact_members_matched"] for x in api.values())
    wins = dict(
        tests=tests["passed"],
        chrome=len(chrome["events"]),
        edge=len(edge["events"]),
        facts=sum(x["facts_checked"] for x in report["all_dates"].values()),
        fresh=round(fresh["prepare_s"], 2),
        replay=round(clone["prepare_s"], 2),
        unshifted=round(plain["prepare_s"], 2),
        seconds=round(report["elapsed_s"], 2),
        p50=round(api["official"]["p50_ms"], 2),
        p95=round(api["official"]["p95_ms"], 2),
        diagnosisP50=round(api["diagnosis"]["p50_ms"], 2),
        diagnosisP95=round(api["diagnosis"]["p95_ms"], 2),
        files=len(rows),
        labs=len(LABS),
        faults=len(lab["faults"]),
        imports=len(report["imports"]),
        parity=practice["checks"],
    )
    return dict(
        study=study,
        checks=dict(shifted=True, reference=True, balanced=True),
        lab=lab,
        history_test=history,
        rows=rows,
        wins=wins,
    )


def adapter():
    # Reuse the local form with the exercise in place of the HTTP transport.
    js = Path("secondquery/static/app.js").read_text(encoding="utf-8")
    js = (
        js[: js.index("async function request(")]
        + "const request = globalThis.practiceRequest;\n\n"
        + js[js.index("function validMinimum(") :]
    )
    for source, replacement in (
        ('const views = ["study",', 'const views = ["study", "sandbox",'),
        ('active === "study"', 'active === "sandbox"'),
        ('!$("study").hidden', '!$("sandbox").hidden'),
        ('option("Other SNOMED code…", "other")', ""),
    ):
        assert js.count(source) == 1
        js = js.replace(source, replacement)
    assert "fetch(" not in js
    return js.replace("Check the local server and retry.", "Reload this page and retry.").replace(
        "The local study could not respond. Check the server and retry.",
        "The practice exercise could not respond. Reload and retry.",
    )


def build(output):
    if not __debug__:
        raise RuntimeError("Run with checks enabled.")
    output.mkdir(parents=True, exist_ok=True)
    if output.resolve() != Path("hosted/public").resolve() and any(output.iterdir()):
        raise ValueError("Use a fresh isolated output folder")
    static = Path("secondquery/static")
    files = {
        "static/" + name: (static / name).read_bytes()
        for name in PUBLIC_ASSETS
        if name not in ("index.html", "app.js")
    }
    for name in ("hosted.css", "passage.css", "passage.js", "practice.js", "ui.js", "index.html"):
        files[("" if name == "index.html" else "static/") + name] = (
            Path("hosted") / name
        ).read_bytes()
    files["static/app.js"] = adapter().encode()
    files["info.json"] = encode_info()
    files["static/evidence.js"] = (
        "const evidence = " + json.dumps(approved(), allow_nan=False) + ";\n"
    ).encode()
    for ext, record in (
        ("mp4", read("reports/film.json")["attempts"][-1]),
        ("pdf", read("reports/proposal.json")["events"][-1]),
    ):
        filename = "Second-Query." + ext
        data = (Path("deliverables") / filename).read_bytes()
        assert hashlib.sha256(data).hexdigest() == record["sha256"]
        files[filename] = data
    files["workbench.html"] = files.pop("index.html")
    for filename in ("scene.webp", "scene-mobile.webp", "share.png"):
        files[filename] = (Path("hosted") / filename).read_bytes()
    serif = Path("hosted/node_modules/@fontsource/instrument-serif")
    italic = "instrument-serif-latin-400-italic.woff2"
    files["static/fonts/" + italic] = (serif / "files" / italic).read_bytes()
    files["static/fonts/instrument-serif-LICENSE.txt"] = (serif / "LICENSE").read_bytes()
    if output.resolve() == Path("hosted/public").resolve():
        Path("hosted/evidence.json").write_text(
            json.dumps(approved(), indent=2, allow_nan=False), encoding="utf-8"
        )
    for name, data in files.items():
        assert all(
            token not in data for token in (b".private/", b"BEGIN PRIVATE KEY", b"event/originals/")
        )
        path = output / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    print(json.dumps(build(parser.parse_args().output), indent=2))
