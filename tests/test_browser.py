"""The dashboard's main path in a real browser, against the real server."""
import json
from pathlib import Path

import pytest

from invigilator.launcher import Session

sync_api = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed")


def test_the_main_path_through_every_page():
    with sync_api.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except sync_api.Error:
            pytest.skip("No browser for Playwright. Run: python -m playwright install chromium")
        with browser, Session() as session:
            page = browser.new_page()
            page.set_default_timeout(30_000)
            problems = []
            page.on("console", lambda m: m.type == "error" and problems.append(m.text))
            page.on("pageerror", lambda error: problems.append(str(error)))
            page.goto(f"{session.url}/#token={session.token}")

            page.get_by_role("button", name="Set a paper").click()
            page.locator(".stamp.ok").wait_for()
            assert session.token not in page.url

            page.locator(".questions button").first.click()
            page.get_by_text("AI calls, as reported by the agents").wait_for()

            for button in ("Stop everything", "Resume everything"):
                page.get_by_role("button", name=button).click()
                page.get_by_label("Reason, kept in the audit log").fill("testing")
                page.locator("#ask-go").click()
                page.locator("#ask").wait_for(state="hidden")
            page.locator("#resume-all").wait_for(state="detached")
            assert session.operator.get("/api/state")["paused"] is False

            page.get_by_role("link", name="Audit log").click()
            page.get_by_text("Not tampered with").wait_for()
            page.get_by_label("Result").select_option(label="Changed a score")
            page.locator("#view-log .toggle").first.click()
            page.get_by_text("Exact time").wait_for()
            with page.expect_download() as saved:
                page.get_by_role("button", name="Download these entries").click()
            lines = Path(saved.value.path()).read_text("utf-8").splitlines()
            assert lines and all(json.loads(line)["change"] for line in lines)

            page.get_by_role("link", name="Attacks").click()
            page.get_by_role("button", name="Surprise attack").click()
            page.get_by_text("Which attack is it?").wait_for()
            page.get_by_text("The surprise was:").wait_for(timeout=60_000)
            assert problems == []
