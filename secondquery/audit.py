"""Human-readable local operator report. Never mount the workspace on the web app."""

from __future__ import annotations

from html import escape

from .study import ROLES

STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#f0f6f4;color:#0c3033;font:16px/1.5 system-ui,sans-serif}
main{max-width:1100px;margin:36px auto;padding:0 24px}
header,section{border:1px solid #cbdcd6;border-radius:18px;padding:24px 30px;margin-bottom:18px;background:white}
header{background:#073d40;color:#fff;border:0}
header p{margin:0;color:#bdeee0}header small{font:bold 13px monospace;color:#8fe9d3;letter-spacing:1px}
h1{margin:17px 0 4px;font-size:clamp(27px,4vw,44px);line-height:1.2;letter-spacing:-.03em}
h2{font-size:22px;margin:0 0 5px;letter-spacing:-.02em}p{margin:6px 0;color:#456467}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:18px;margin:14px 0}
.grid section{margin:0}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td{text-align:right;padding:10px 7px;border-bottom:1px solid #dce7e3}
th:first-child,td:first-child{text-align:left;padding-left:0}
th:last-child,td:last-child{padding-right:0}
td{white-space:nowrap}thead th{font-size:14px;color:#456467}
tbody th{font-weight:500}tfoot{color:#006657;font-weight:700}
caption{text-align:left;font-size:14px;color:#456467;padding-bottom:8px}
.scroll{overflow:auto;margin:12px 0}
details{margin-top:12px}summary{cursor:pointer;padding:8px 0;color:#006657;font-weight:600}
li{padding:3px 0}footer{padding-bottom:24px;color:#456467;font-size:14px}
@media(max-width:780px){.grid{grid-template-columns:1fr}main{padding:0 10px;margin:12px auto}
section,header{padding:18px}th,td{font-size:14px}}
@media print{body{background:#fff;font-size:11pt}main{margin:0;padding:0}
header{background:white;color:#073d40}header small,header p{color:#073d40}
section{break-inside:avoid}.grid{display:block}.grid section{margin:12px 0}summary{display:none}
details:not([open]){display:none}th,td{padding:4px}}
"""

LABELS = {
    "blank_death": "No death date supplied",
    "blank_stop": "No stop date supplied",
    "blank_encounter": "No encounter reference",
    "blank_payer": "No payer reference",
    "blank_unit": "No unit supplied",
    "categorical": "Categorical observations",
    "code_only": "Product identified by code only",
    "combination": "Multi-ingredient prescriptions",
    "exact_duplicate": "Exact repeats removed",
    "generic_fallback": "Generic name fallback",
    "ignored_death": "Invalid death date set to null",
    "ignored_stop": "Invalid stop date set to null",
    "reviewed_product": "Reviewed product matches",
    "time_to_day": "Timestamps reduced to calendar days",
    "unit_case": "Unit capitalization normalized",
    "volume_conversion": "Converted from g/dL to g/L",
    "wrong_unit": "Unit failed the per-test rule",
    "unknown_patient": "No matching retained patient",
}


def _rule_table(role, rules):
    rows = sorted(rules.items(), key=lambda item: (-item[1], item[0]))
    active = "".join(
        f'<tr><th scope="row">{escape(LABELS.get(key, key.replace("_", " ").capitalize()))}</th>'
        f"<td>{hits:,}</td></tr>"
        for key, hits in rows
        if hits
    )
    zero = [escape(key.replace("_", " ")) for key, hits in rows if not hits]
    body = (
        f"<table><caption>Rows matching each rule</caption><tbody>{active}</tbody></table>"
        if active
        else "<p>No rules matched.</p>"
    )
    if zero:
        body += (
            f"<details><summary>{len(zero)} rules with no matches</summary>"
            f"<p>{', '.join(zero)}.</p></details>"
        )
    return f"<section><h2>{role.title()}</h2>{body}</section>"


def operator_report(report: dict) -> str:
    """Render only predefined aggregates. Never include requests, identities or raw errors."""
    files = report["files"]
    fields = ("input", "retained", "removed", "rejected", "facts")
    totals = {key: sum(files[role][key] for role in ROLES) for key in fields}
    if (
        report["balanced"] is not True
        or set(files) != set(ROLES)
        or set(report["reference"]) != {"same_members", "same_index_dates"}
        or any(passed is not True for passed in report["reference"].values())
    ):
        raise ValueError("Report requires verified study")
    for role in ROLES:
        row = files[role]
        if (
            any(type(row[k]) is not int or row[k] < 0 for k in fields)
            or not row["rules"]
            or any(type(n) is not int or not 0 <= n <= row["input"] for n in row["rules"].values())
            or row["rules"].get("exact_duplicate") != row["removed"]
            or row["facts"] < row["retained"]
            or (role != "medications" and row["facts"] != row["retained"])
        ):
            raise ValueError("Invalid operator counts")
        if row["input"] != row["retained"] + row["removed"] + row["rejected"]:
            raise ValueError("Unbalanced operator report")

    def table_row(title, values):
        data = "".join(f"<td>{values[key]:,}</td>" for key in fields)
        return f'<tr><th scope="row">{title}</th>{data}</tr>'

    rows = "".join(table_row(role.title(), files[role]) for role in ROLES)
    tables = "".join(_rule_table(role, files[role]["rules"]) for role in ROLES)
    mode = "Per-person date shifts enabled" if report["shifted"] else "Original dates retained"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';base-uri 'none'">
<title>Second Query · Import audit</title><style>{STYLE}</style></head>
<body><main><header><small>SECOND QUERY &nbsp; / &nbsp; PRIVATE OPERATOR REPORT</small>
<h1>{totals["input"]:,} source rows reconciled</h1>
<p>{mode} &nbsp; · &nbsp; Independent cohort and first dates matched
&nbsp; · &nbsp; {report["seconds"]["total"]:.2f} s through finalization</p></header>
<section><h2>Where the rows went</h2>
<p>Each input row was kept, removed as an exact repeat, or rejected. A prescription can produce several ingredient facts.</p>
<div class="scroll" role="region" aria-label="Source reconciliation" tabindex="0"><table>
<thead><tr><th>Source</th><th>Input</th><th>Kept</th><th>Removed</th><th>Rejected</th><th>Facts</th></tr></thead>
<tbody>{rows}</tbody><tfoot>{table_row("All sources", totals)}</tfoot></table></div></section>
<section><h2>Rule counts</h2><p>One row can match several rules. Missing optional fields and normalizations can be valid.
Use the table above for mutually exclusive outcomes.</p></section>
<div class="grid">{tables}</div>
<footer>For the trusted operator only. These are source row counts, not approved research results.
Keep the report and all other study files private. Exact rule names are in audit.json.</footer></main></body></html>
"""
