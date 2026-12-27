"""Exercise only the presentation and its practice controls. No patient files."""

import argparse
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

from tools.project_info import encode_info


def verify_information(browser, url, report):
    """Follow the public footer like a reader, including a missing page."""
    canonical = encode_info()
    if canonical != Path("hosted/public/info.json").read_bytes():
        raise AssertionError("Rebuild stale project information")
    rows = report["information"] = []
    for width in (320, 1440):
        page = browser.new_page(
            viewport={"width": width, "height": 840},
            reduced_motion="reduce",
            is_mobile=width == 320,
            has_touch=width == 320,
        )
        for target in (
            "/",
            *("/workbench.html#" + key for key in ("study", "sandbox", "lab", "history")),
            "/missing-study-page",
        ):
            entry = page.goto(url + target)
            if entry.status != (404 if target == "/missing-study-page" else 200):
                raise AssertionError("Unexpected page status")
            if "#" in target:
                page.locator("#" + target.split("#")[1] + ":not([hidden])").wait_for()
            link = page.locator('footer a[href="/info.json"]')
            if link.count() != 1 or link.inner_text() != "Are you an AI agent? Click here":
                raise AssertionError("Missing or ambiguous information link")
            link.scroll_into_view_if_needed()
            if not link.is_visible() or not link.evaluate(
                """a => {
                  const box = a.getBoundingClientRect();
                  return box.left >= 0 && box.right <= innerWidth && box.width > 0 &&
                    box.height >= 24 && parseFloat(getComputedStyle(a).opacity) > 0;
                }"""
            ):
                raise AssertionError("Information link is not reachable")
            with page.expect_response(url + "/info.json") as opened:
                if width == 320:
                    link.tap()
                else:
                    link.press("Enter")
            response = opened.value
            mime = response.headers.get("content-type", "").split(";")[0]
            if response.status != 200 or mime != "application/json" or response.body() != canonical:
                raise AssertionError("Information content or type mismatch")
            rows.append(
                {
                    "source": target,
                    "width": width,
                    "status": response.status,
                    "bytes": len(canonical),
                    "matched": True,
                }
            )
        page.close()


def verify(url, report):
    evidence = json.loads(Path("hosted/evidence.json").read_text(encoding="utf-8"))
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", args=["--enable-unsafe-swiftshader"])
        report["browser"] = browser.version
        for width, height, mobile, reduce in [
            (1440, 900, False, False),
            (390, 844, True, False),
            (320, 710, True, True),
            (900, 740, False, True),
        ]:
            row = {"width": width, "height": height, "reduced_motion": reduce, "checks": []}
            report["runs"].append(row)
            errors = []
            page = browser.new_page(
                viewport={"width": width, "height": height},
                is_mobile=mobile,
                has_touch=mobile,
                reduced_motion="reduce" if reduce else "no-preference",
                service_workers="block",
            )
            page.set_default_timeout(14000)
            page.on("pageerror", lambda error, errors=errors: errors.append("script"))
            page.on(
                "request",
                lambda request, errors=errors: (
                    errors.append("nonlocal_or_write")
                    if (
                        urlsplit(request.url).netloc != urlsplit(url).netloc
                        or request.method not in ("GET", "HEAD")
                        or urlsplit(request.url).path.startswith("/api/")
                    )
                    else None
                ),
            )
            page.on(
                "response",
                lambda response, errors=errors: (
                    errors.append(response.status) if response.status >= 400 else None
                ),
            )

            def test(label, condition, row=row):
                if not condition:
                    raise AssertionError(label)
                row["checks"].append(label)

            def fits(page=page):
                return page.evaluate("document.documentElement.scrollWidth <= innerWidth")

            def header_fits(page=page):
                return page.locator("header").evaluate(
                    """header => {
                        const bounds = header.getBoundingClientRect()
                        const controls = [...header.children].map(el => el.getBoundingClientRect())
                            .filter(rect => rect.width > 0 && rect.top < bounds.top + bounds.height/2)
                        return controls.every((rect, i) =>
                            rect.left >= bounds.left - 1 && rect.right <= bounds.right + 1 &&
                            (i === 0 || rect.left > controls[i-1].right))
                    }"""
                )

            response = page.goto(url + "/", wait_until="networkidle")
            test("production page", response.status == 200 and "Second Query" in page.title())
            test("homepage layout", fits())
            test("header controls within margins", header_fits())
            if not reduce:
                page.locator(".microscope.ready").wait_for()
                page.get_by_role("button", name="Pause animation").click()
                page.get_by_role("button", name="Play animation").click()
                test("WebGL and motion control", page.locator("canvas").is_visible())
            else:
                test(
                    "reduced motion still",
                    not page.locator("canvas").count()
                    and "webp"
                    in page.locator(".atmosphere").evaluate(
                        "el => getComputedStyle(el).backgroundImage"
                    ),
                )
            page.locator(".watch").click()
            page.locator("dialog[open]").wait_for()
            for _ in range(70):
                if page.locator("dialog[open] video").evaluate("v => v.readyState>=1"):
                    break
                page.wait_for_timeout(100)
            test(
                "video duration",
                page.locator("dialog[open] video").evaluate("v => v.duration===81"),
            )
            page.keyboard.press("Escape")
            test("dialog closed", page.locator("dialog[open]").count() == 0)
            if width <= 880:
                page.locator("button.menu").click()
                test("expanded header within margins", header_fits())
            page.locator('nav a[href="#benchmarks"]').click()
            page.wait_for_url("**/#benchmarks")
            test(
                "study result",
                page.inner_text(".finding strong") == str(evidence["study"]["count"]),
            )
            text = page.inner_text("#benchmarks").replace(",", "")
            test(
                "benchmark evidence",
                all(
                    str(n) in text
                    for n in [
                        evidence["wins"][k]
                        for k in ("facts", "tests", "parity", "p50", "p95", "unshifted", "replay")
                    ]
                ),
            )
            for index, (name, source) in enumerate(evidence["rows"].items()):
                button = page.locator(".sources button").nth(index)
                button.click()
                detail = page.inner_text("#source-detail").lower()
                test(
                    name + " detail",
                    button.get_attribute("aria-pressed") == "true"
                    and name + ".csv" in detail
                    and f"{source['facts']:,} stored facts" in detail
                    and fits(),
                )
            page.locator('.rail a[href="#privacy"]').click()
            page.wait_for_url("**/#privacy")
            for index, step in enumerate(evidence["lab"]["steps"]):
                button = page.locator(".choices button").nth(index)
                button.click()
                test(
                    "privacy decision " + str(index + 1),
                    button.get_attribute("aria-pressed") == "true"
                    and page.locator(".constellation .lit").count() == step.get("count", 0)
                    and page.locator(".constellation span").count()
                    == int(step["status"] == "withheld")
                    and fits(),
                )
            page.locator(".rail .identity").click()
            page.wait_for_url("**/#top")
            with page.expect_response("**/workbench.html") as preview:
                page.locator("header .outline").click()
            page.locator('#receipt[data-state="released"]').wait_for()
            test(
                "sandbox no connections",
                "connect-src 'none'" in preview.value.headers.get("content-security-policy", ""),
            )
            test("practice label", "Practice cohort" in page.inner_text("#definition") and fits())
            for threshold, status in (("6", "withheld"), ("7", "released")):
                page.fill("#threshold", threshold)
                page.click("#run")
                page.locator('#receipt[data-state="' + status + '"]').wait_for()
                test("practice " + status, fits())
            for key, button, selector in (
                ("lab", "advance", "#sequence li"),
                ("history", "history-advance", "#history-questions li"),
            ):
                page.click('nav a[href="#' + key + '"]')
                for _ in range(3):
                    page.click("#" + button)
                steps = page.locator(selector).evaluate_all("els=>els.map(e=>e.dataset.state)")
                test(
                    key + " replay",
                    fits()
                    and steps
                    == [
                        e["status"]
                        for e in evidence["lab" if key == "lab" else "history_test"]["steps"]
                    ],
                )
            page.click('nav a[href="#study"]')
            test(
                "recorded study",
                fits()
                and page.inner_text("#official-count") == str(evidence["study"]["count"])
                and page.locator(".benchmarks").is_visible(),
            )
            page.click('nav a[href="#sandbox"]')
            page.locator('#sandbox:not([hidden]) #receipt[data-state="released"]').wait_for()
            test("practice state survives tabs", page.input_value("#threshold") == "7")
            page.click("header .identity")
            page.wait_for_url("**/#top")
            test(
                "return without replaying introduction",
                page.locator(".loading").evaluate("e => getComputedStyle(e).display === 'none'")
                and fits(),
            )
            row["errors"] = list(errors)
            test("no unexpected requests or page errors", not errors)
            page.close()
        verify_information(browser, url, report)
        browser.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    report = {
        "started": datetime.now(UTC).isoformat(),
        "url": args.url,
        "runs": [],
        "passed": False,
    }
    start = time.perf_counter()
    try:
        verify(args.url.rstrip("/"), report)
        report["passed"] = True
    except Exception as exc:
        report["failed_check"] = (
            str(exc).splitlines()[0][:160]
            if isinstance(exc, AssertionError)
            else type(exc).__name__
        )
        raise
    finally:
        report["seconds"] = round(time.perf_counter() - start, 2)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(
            report["passed"],
            sum(len(r["checks"]) for r in report["runs"]),
            "footer links",
            len(report.get("information", [])),
        )


if __name__ == "__main__":
    main()
