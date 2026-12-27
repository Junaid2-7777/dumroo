"""Smoke-test a running local workspace. Only the default study and isolated tests run.

From the repository root, run "python -m tools.browser_test --port 8765".
Use --channel chrome or --channel msedge for an installed browser instead of
the Chromium distribution bundled with Playwright.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from time import perf_counter
from urllib.parse import urlsplit

from playwright.sync_api import Browser, Route, sync_playwright

from secondquery.query import OFFICIAL

SCREENSHOTS = Path(".private/screenshots")
SIZES = {"desktop": (1440, 900), "mobile": (390, 844)}


def check_page(browser: Browser, base: str, name: str, results: list[dict]) -> None:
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
        page.screenshot(path=SCREENSHOTS / filename, full_page=True)
        check(f"{view} width", not overflow, pixels=[width, height], screenshot=filename)

    page.on("pageerror", lambda _: errors.append("page exception"))
    page.on("console", lambda msg: errors.append("console error") if msg.type == "error" else None)
    page.route("**/*", allow_local)
    page.set_default_timeout(15000)
    start = perf_counter()
    with page.expect_response(base + "/api/count") as first_count:
        response = page.goto(base + "/")
    page.wait_for_selector('#receipt[data-state="released"]')
    elapsed = round((perf_counter() - start) * 1000, 2)
    answer = first_count.value.json()
    check(
        "default automatic study release matches API",
        answer["status"] == "released"
        and page.inner_text("#count") == f"{answer['count']:,}"
        and page.inner_text("#definition") == answer["definition"]
        and page.inner_text("#receipt-id") == answer["receipt"],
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
        "study checks",
        page.locator("#checks .pass").count() == 3,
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
        "selecting the current test keeps the released result",
        page.is_hidden("#lab-picker") and page.inner_text("#receipt-id") == answer["receipt"],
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
    page.wait_for_selector('#receipt[data-state="released"]')
    check("unchanged receipt after lab", page.inner_text("#receipt-id") == answer["receipt"])
    check(
        "only default question and isolated tests, no browser errors",
        not errors
        and requests.count("/api/count")
        == requests.count("/api/demo")
        == requests.count("/api/history-test")
        == 1,
        browser_errors=errors,
    )
    page.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--channel", choices=["chrome", "msedge"])
    parser.add_argument("--report", type=Path, default=Path(".private/browser.json"))
    args = parser.parse_args()
    report = {
        "started": datetime.now().astimezone().isoformat(),
        "scope": "Local study preset, lab and history test, Playwright Chromium emulation",
        "channel": args.channel or "chromium",
        "events": [],
        "passed": False,
    }
    SCREENSHOTS.mkdir(exist_ok=True, parents=True)
    args.report.parent.mkdir(exist_ok=True, parents=True)
    try:
        with sync_playwright() as runner, runner.chromium.launch(channel=args.channel) as browser:
            report["version"] = browser.version
            for name in SIZES:
                check_page(browser, f"http://127.0.0.1:{args.port}", name, report["events"])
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
