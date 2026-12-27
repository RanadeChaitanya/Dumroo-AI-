"""The dashboard's main path in a real browser, against the real server."""
import pytest

from invigilator.launcher import Session

sync_api = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed")


def test_set_a_paper_read_its_history_then_stop_and_resume():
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
                page.get_by_label("Reason, kept in the day book").fill("testing")
                page.locator("#ask-go").click()
                page.locator("#ask").wait_for(state="hidden")
            page.locator("#resume-all").wait_for(state="detached")
            assert session.operator.get("/api/state")["paused"] is False
            assert problems == []
