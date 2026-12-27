"""Test a running workspace. Only the preset and fixed demos reach the server.

From the repository root, run "python -m tools.browser_test --port 8765".
Use --channel chrome or --channel msedge for an installed browser instead of
the Chromium distribution bundled with Playwright. Follow-up requests are
intercepted locally so these UI checks do not change a study's release history.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from time import perf_counter
from urllib.parse import urlsplit

from playwright.sync_api import Browser, Page, Route, sync_playwright

from secondquery.query import OFFICIAL

SCREENSHOTS = Path(".private/screenshots")
SIZES = {"desktop": (1440, 900), "mobile": (390, 844)}


def check_page(
    browser: Browser, base: str, name: str, results: list[dict], screenshots: Path = SCREENSHOTS
) -> None:
    width, height = SIZES[name]
    page = browser.new_page(
        viewport={"width": width, "height": height},
        is_mobile=name == "mobile",
        has_touch=name == "mobile",
        reduced_motion="reduce",
        service_workers="block",
    )
    errors = []
    requests = []

    def check(label: str, passed: bool, **metrics: object) -> None:
        results.append({"viewport": name, "test": label, "passed": passed, **metrics})
        if not passed:
            raise AssertionError(label)

    def allow_local(route: Route) -> None:
        req = route.request
        url = urlsplit(req.url)
        allowed = req.url.startswith(base + "/") and not url.query
        if req.method == "GET":
            allowed &= url.path in {"/", "/api/study"} or url.path.startswith("/static/")
        elif req.method == "POST":
            allowed &= (
                url.path in {"/api/demo", "/api/history-test"} and req.post_data_json == {}
            ) or (
                url.path == "/api/count"
                and req.post_data_json == OFFICIAL.model_dump(exclude_none=True)
            )
        else:
            allowed = False
        if allowed:
            requests.append(url.path)
            route.continue_()
        else:
            errors.append("unexpected request")
            route.abort()

    def capture(view: str) -> None:
        page.evaluate("document.fonts.ready")
        overflow = page.evaluate("document.documentElement.scrollWidth > innerWidth")
        filename = f"{view}-{name}.png"
        page.screenshot(path=screenshots / filename, full_page=True)
        check(f"{view} width", not overflow, pixels=[width, height], screenshot=filename)

    page.on("pageerror", lambda _: errors.append("page exception"))
    page.on("console", lambda msg: errors.append("console error") if msg.type == "error" else None)
    page.route("**/*", allow_local)
    page.set_default_timeout(15000)
    start = perf_counter()
    with (
        page.expect_response(base + "/api/study") as first_study,
        page.expect_response(base + "/api/count") as first_count,
    ):
        response = page.goto(base + "/")
    study = first_study.value.json()
    answer = first_count.value.json()
    status = answer["status"]
    check("valid API decision", status in ("released", "withheld") and study["minimum"] >= 10)
    page.wait_for_selector(f'#receipt[data-state="{status}"]')
    elapsed = round((perf_counter() - start) * 1000, 2)
    if status == "released":
        matches = (
            answer["count"] >= study["minimum"]
            and page.inner_text("#count") == f"{answer['count']:,}"
            and page.inner_text("#definition") == answer["definition"]
            and page.inner_text("#receipt-id") == answer["receipt"]
            and page.is_visible("#copy")
        )
    else:
        matches = (
            answer == {"status": "withheld"}
            and page.inner_text("#count") == "Withheld"
            and not page.inner_text("#receipt-id")
            and page.is_hidden("#copy")
        )
    check(
        "default automatic study decision matches API",
        matches,
        decision=status,
        navigation_to_result_ms=elapsed,
    )
    policy = response.headers.get("content-security-policy", "")
    check(
        "same-origin policy",
        all(
            f"{tag}-src 'self'" in policy
            for tag in ("default", "connect", "script", "style", "font")
        )
        and "unsafe-" not in policy,
    )
    check(
        "preset checks and configured date mode",
        "preset" in page.inner_text("#check-title").lower()
        and page.inner_text("#balanced") == page.inner_text("#reference") == "Passed"
        and page.inner_text("#shifted") == ("Enabled" if study["checks"]["shifted"] else "Off"),
    )
    page.evaluate("document.fonts.ready")
    check(
        "local fonts",
        page.evaluate(
            "document.fonts.size===2 && [...document.fonts].every(f=>f.status==='loaded')"
        ),
    )
    capture("study")
    page.click("#find-lab")
    page.fill("#lab-search", "4548-4")
    page.keyboard.press("ArrowDown")
    check(
        "keyboard catalog search",
        page.locator("#lab-matches button").count() == 1
        and page.locator('#lab-matches [data-code="4548-4"]:focus').count() == 1,
    )
    page.keyboard.press("Enter")
    check(
        "selecting the current test keeps the original decision",
        page.is_hidden("#lab-picker")
        and page.inner_text("#receipt-id") == answer.get("receipt", "")
        and page.get_attribute("#receipt", "data-state") == status,
    )
    page.locator("button[data-info]").first.click()
    page.wait_for_selector("#protocol[open]")
    page.get_by_role("button", name="Close").click()
    check("protocol close button", page.is_hidden("#protocol"))
    page.locator("button[data-info]").last.click()
    page.keyboard.press("Escape")
    check("protocol Escape", page.is_hidden("#protocol"))
    page.click('nav a[href="#lab"]')
    page.wait_for_selector("#lab-title")
    start = perf_counter()
    for i, state in enumerate(["released", "withheld", "released"], 1):
        page.click("#advance")
        selector = f'#sequence li:nth-child({i})[data-state="{state}"]'
        page.wait_for_selector(selector)
        check(
            f"isolated test step {i} {state}", page.locator("#sequence [data-state]").count() == i
        )
    elapsed = round((perf_counter() - start) * 1000, 2)
    check(
        "withholding and fault checks",
        page.inner_text("#sequence li:nth-child(2) strong") == "Withheld"
        and page.inner_text("#verified") == "Verified"
        and page.locator(".fault.pass").count() == 4,
        three_lab_interactions_ms=elapsed,
    )
    capture("lab")
    page.click('#lab a[href="#history"]')
    page.wait_for_selector("#history-title")
    check(
        "active history navigation",
        page.locator('nav a[href="#history"][aria-current="page"]').count() == 1,
    )
    start = perf_counter()
    with page.expect_response(base + "/api/history-test") as comparison:
        page.click("#history-advance")
    data = comparison.value.json()
    for step in range(1, 4):
        if step > 1:
            page.keyboard.press("Enter")
        page.wait_for_selector(f'#history-workspace[data-step="{step}"]')
        expected = data["steps"][step - 1]
        row = page.locator(f"#history-questions li:nth-child({step})")
        check(
            f"history question {step}",
            row.get_attribute("data-state") == expected["status"]
            and page.locator("#history-questions li[data-state]").count() == step
            and row.locator("strong").inner_text()
            == (f"{expected['count']:,} patients" if step < 3 else "Withheld"),
        )
    elapsed = round((perf_counter() - start) * 1000, 2)
    check(
        "history diagram shows only categories, pairwise and combined decisions agree with API",
        data["verified"] is True
        and data["pairwise"] == [True, True]
        and data["steps"][2] == {"status": "withheld"}
        and page.locator("#matrix-table tbody td").all_inner_texts()
        == ["Both", "A only", "B only", "Neither"]
        and page.locator("#history-comparison dd").all_inner_texts()
        == ["Permitted", "Permitted", "Withheld"],
        three_history_interactions_ms=elapsed,
    )
    # Leave the keyboard focus indication intact in the app and move to the
    # section heading before capturing the complete result.
    page.click("#history-title")
    capture("history")
    page.click('#history a[href="#lab"]')
    check("lab progress preserved", page.locator("#sequence [data-state]").count() == 3)
    page.click('#lab a[href="#study"]')
    page.wait_for_selector(f'#receipt[data-state="{status}"]')
    check(
        "unchanged receipt after lab", page.inner_text("#receipt-id") == answer.get("receipt", "")
    )
    check_editor(page, base, check, study, answer, data)
    check(
        "only preset and fixed demos reached server, no browser errors",
        not errors
        and requests.count("/api/count")
        == requests.count("/api/demo")
        == requests.count("/api/history-test")
        == 1,
        browser_errors=errors,
    )
    page.close()


def check_editor(
    page: Page, base: str, check: Callable, study: dict, preset: dict, history: dict
) -> None:
    """Assert editor behavior with browser-only doubles, independent of study membership."""
    sent = []
    decision = {"status": "withheld"}

    def intercept(route: Route) -> None:
        sent.append(route.request.post_data_json)
        route.fulfill(json=decision)

    # Playwright checks the most recently registered matching route first.
    # The existing allowlist still rejects any other requests.
    page.route(base + "/api/count", intercept)
    page.click("#find-lab")
    page.fill("#lab-search", "glucose")
    page.keyboard.press("Enter")
    check("multiple matches focus first", page.locator("#lab-matches button:focus").count() == 1)
    page.keyboard.press("Enter")
    check(
        "new lab clears value and copy",
        page.locator("#threshold:focus").count() == 1
        and page.input_value("#threshold") == ""
        and page.is_hidden("#copy")
        and page.get_attribute("#receipt", "data-state") == "draft",
    )

    def rejects(field: str, value: str) -> None:
        page.fill(field, value)
        page.click("#run")
        check(
            f"{field} rejects invalid input before request",
            not sent
            and page.input_value(field) == value
            and page.is_visible("#form-error")
            and page.locator(field + '[aria-invalid="true"]:focus').count() == 1,
        )

    rejects("#threshold", "-99999999999999.00000000009")
    page.select_option("#lab-test", "4548-4")
    page.fill("#threshold", "5.7")
    page.select_option("#diagnosis", "other")
    rejects("#custom-diagnosis", "1" * 19)
    page.select_option("#diagnosis", "44054006")
    page.select_option("#timing", "custom")
    rejects("#min-days", "0")
    page.fill("#min-days", "7")
    rejects("#max-days", "6")
    page.fill("#max-days", "14")
    check(
        "custom interval draft and preset scope",
        "7–14" in page.inner_text("#preview")
        and "preset" in page.inner_text("#checks")
        and "edited" in page.inner_text("#result-heading").lower(),
    )
    page.click("#run")
    page.wait_for_selector('#receipt[data-state="withheld"]')
    check(
        "mocked follow-up receives exact interval, no stale result",
        sent == [dict(study["question"], min_days=7, max_days=14)]
        and page.inner_text("#count") == "Withheld"
        and page.is_hidden("#copy")
        and not page.inner_text("#receipt-id")
        and page.locator("#receipt:focus").count() == 1,
    )
    page.select_option("#drug", "")
    page.select_option("#lab-test", "")
    check(
        "disabled age and timing, preview limited to diagnosis",
        all(
            page.is_disabled("#" + field) for field in ("min-age", "timing", "max-days", "min-days")
        )
        and page.inner_text("#preview") == "Diabetes (SNOMED 44054006)",
    )
    decision = {"status": "released", "count": 1, "receipt": "SQ-00000000", "definition": "test"}
    page.click("#run")
    page.wait_for_selector('#receipt[data-state="unavailable"]')
    check(
        "no inactive filters sent, malformed release hidden",
        sent[-1] == {"diagnosis": "44054006"}
        and page.is_hidden("#copy")
        and page.is_visible("#retry"),
    )
    decision = {"status": "withheld"}
    page.click("#retry")
    page.wait_for_selector('#receipt[data-state="withheld"]')
    check("retry preserves criteria", sent[-1] == sent[-2] and len(sent) == 3)
    decision = preset
    page.click("#reset")
    page.wait_for_selector(f'#receipt[data-state="{preset["status"]}"]')
    check(
        "restore clears custom fields and replays the original decision",
        sent[-1] == study["question"]
        and len(sent) == 4
        and page.is_hidden("#preview")
        and page.is_hidden("#min-days")
        and not page.input_value("#max-days"),
    )

    page.set_viewport_size({"width": 320, "height": 730})
    page.select_option("#diagnosis", "433144002")
    page.select_option("#lab-test", "33914-3")
    value = "-99999999999999.1234567890"
    page.fill("#threshold", value)
    preview = page.inner_text("#preview")
    check(
        "narrow draft preserves full diagnosis, LOINC and decimal",
        all(token in preview for token in ("stage 3", "433144002", "33914-3", value))
        and page.evaluate("document.documentElement.scrollWidth <= innerWidth"),
    )
    page.set_viewport_size({"width": 680, "height": 260})
    page.click("#find-lab")
    check(
        "short screen can read first result",
        page.evaluate(
            "document.querySelector('#lab-matches').clientHeight >= "
            "document.querySelector('#lab-matches button').offsetHeight"
        ),
    )
    page.keyboard.press("Escape")

    # Inconsistent or partial demos must never earn a verification badge.
    page.route(
        base + "/api/demo",
        lambda r: r.fulfill(json={"verified": True, "faults": [], "steps": history["steps"]}),
    )
    page.click('nav a[href="#lab"]')
    page.click("#advance")
    page.wait_for_selector('#advance:has-text("Retry test")')
    check(
        "incomplete lab fails closed",
        not page.inner_text("#verified") and not page.locator("#sequence [data-state]").count(),
    )
    page.route(base + "/api/history-test", lambda r: r.fulfill(json=dict(history, minimum=1)))
    page.click('nav a[href="#history"]')
    page.click("#history-advance")
    page.wait_for_selector('#history-advance:has-text("Retry test")')
    check(
        "invalid demo minimum fails closed",
        not page.locator("#history-questions [data-state]").count(),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--channel", choices=["chrome", "msedge"])
    parser.add_argument("--report", type=Path, default=Path(".private/browser.json"))
    parser.add_argument("--screenshots", type=Path, default=SCREENSHOTS)
    args = parser.parse_args()
    report = {
        "started": datetime.now().astimezone().isoformat(),
        "scope": "Real local preset and fixed demos. Editor, malformed and retry checks use intercepted responses in Playwright Chromium emulation.",
        "channel": args.channel or "chromium",
        "events": [],
        "passed": False,
    }
    args.screenshots.mkdir(exist_ok=True, parents=True)
    args.report.parent.mkdir(exist_ok=True, parents=True)
    try:
        with sync_playwright() as runner, runner.chromium.launch(channel=args.channel) as browser:
            report["version"] = browser.version
            for name in SIZES:
                check_page(
                    browser,
                    f"http://127.0.0.1:{args.port}",
                    name,
                    report["events"],
                    args.screenshots,
                )
            report["passed"] = True
    except Exception as exc:
        report["error_type"] = type(exc).__name__
        raise
    finally:
        report["finished"] = datetime.now().astimezone().isoformat()
        args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"{args.report} — {len(report['events'])} checks, passed={report['passed']}")


if __name__ == "__main__":
    main()
