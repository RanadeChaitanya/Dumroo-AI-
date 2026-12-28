"""The dashboard's main path in a real browser, against the real server."""
import json
from pathlib import Path

import httpx
import pytest

from invigilator import crypto
from invigilator.contracts import CardClaim
from invigilator.launcher import Session
from invigilator.registry import JOIN_PREFIX

sync_api = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed")


def ask_to_join(url: str) -> str:
    """An agent with no invite proves its key and gets a code for its owner."""
    key = crypto.new_private_key()
    card = CardClaim(name="Newcomer", role="solver", description="Made up", classes=[8],
                     skills=["percentages"], model="scripted")
    with httpx.Client(base_url=url) as client:
        begun = client.post("/api/join", json={"public_key": crypto.public_key(key),
                                               "claim": card.model_dump()}).json()
        return client.post("/api/join/confirm", json={
            "challenge_id": begun["challenge_id"],
            "signature": crypto.sign(key, JOIN_PREFIX + begun["challenge"].encode()),
        }).json()["code"]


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

            page.get_by_role("button", name="Use the example").click()
            page.get_by_role("button", name="Draft the brief").click()
            page.get_by_text("Not possible: Diagrams").wait_for()
            assert not page.get_by_label("Percentages").is_checked()
            assert "school fair" in page.get_by_label("Context").input_value()
            page.get_by_role("button", name="Start the agents").click()
            page.locator(".scene").first.wait_for()  # opens on the story while agents work
            page.locator(".title .badge", has_text="Released").wait_for()
            # The finished paper takes over by itself, and one line says the answers agreed
            page.locator(".stamp.ok").wait_for()
            page.get_by_text("every answer matched").wait_for()
            page.get_by_role("tab", name="What happened").click()
            page.locator(".scene", has_text="PaperSetter wrote 5 questions").wait_for()
            page.get_by_role("tab", name="Runtime log").click()
            log = page.locator("#pane-runtime")
            log.locator("tr", has_text="Hired PaperSetter").wait_for()
            # Pointing at a hire says why, and pointing at an agent shows its card
            card = page.locator("#hover")
            log.locator(".decision").first.hover()
            card.get_by_text("Why PaperSetter?").wait_for()
            page.locator(".stages .agent", has_text="PaperSetter").hover()
            card.get_by_text("jobs passed").wait_for()
            page.keyboard.press("Escape")
            card.wait_for(state="hidden")
            log.get_by_role("button", name="Show all columns").click()
            log.locator("tr", has_text="Selected PaperSetter").wait_for()
            log.get_by_label("Component").select_option("agent.model")
            assert log.locator("tbody .c-tokens").first.inner_text()
            log.locator(".toggle").first.click()
            log.get_by_text("Tokens out").wait_for()
            # Every hire says why, for the agent chosen and for those that were not
            page.get_by_role("tab", name="Agent selection").click()
            assert page.locator(".selection").count() >= 4
            contest = page.locator(".selection", has=page.locator(".cards > li + li")).first
            contest.get_by_text("Full comparison").click()
            contest.get_by_text("Behind on ").first.wait_for()
            page.get_by_role("tab", name="Message flow").click()
            # Tools, model calls and messages between two agents, not only through the coordinator
            page.get_by_role("button", name="Everything").click()
            page.locator(".step.tool", has_text="Calculator").first.click()
            page.get_by_text("Every key equals its formula").wait_for()
            for asks in ("Ask: answer units", "Reply: steps of working"):
                assert page.get_by_role("button", name=asks).count()
            page.get_by_role("tab", name="Question paper").click()
            page.locator(".stamp.ok").wait_for()
            assert session.token not in page.url

            page.locator(".questions button").first.click()
            page.get_by_text("Model calls, as reported by the agents").wait_for()

            # An attack started here is named on the same page
            page.get_by_role("button", name="Impersonate an agent").click()
            page.locator(".detected li", has_text="Forged identity").first.wait_for()
            page.get_by_role("link", name="Read the full report").click()
            assert page.locator("#row-impersonation").get_attribute("aria-expanded") == "true"

            for button in ("Stop network", "Resume network"):
                page.get_by_role("button", name=button).click()
                page.get_by_label("Reason, kept in the audit log").fill("testing")
                page.locator("#ask-go").click()
                page.locator("#ask").wait_for(state="hidden")
            page.locator("#resume-all").wait_for(state="detached")
            assert session.operator.get("/api/state")["paused"] is False

            page.get_by_role("link", name="Audit log").click()
            page.get_by_text("Integrity verified").wait_for()
            page.locator("#log-result").select_option(label="Changed a score")
            page.locator("#view-log .toggle").first.click()
            page.get_by_text("Exact time").wait_for()
            with page.expect_download() as saved:
                page.get_by_role("button", name="Export JSONL").click()
            lines = Path(saved.value.path()).read_text("utf-8").splitlines()
            assert lines and all(json.loads(line)["change"] for line in lines)

            page.get_by_role("link", name="Attacks").click()
            page.get_by_role("button", name="Surprise attack").click()
            page.get_by_text("Which attack is it?").wait_for()
            page.get_by_text("The surprise was:").wait_for(timeout=60_000)

            page.goto(f"{session.url}/owner.html")
            page.get_by_label("Owner name").fill("Tara Tutors")
            page.get_by_label("Password", exact=True).fill("made-up-for-tests")
            page.get_by_role("button", name="Open an account").click()
            page.get_by_text("No agents yet").wait_for()
            code = ask_to_join(session.url)
            page.get_by_label("Code", exact=True).fill(code)
            page.get_by_role("button", name="Find it").click()
            page.get_by_role("button", name="Approve it").click()
            page.get_by_label("Your password").fill("made-up-for-tests")
            page.get_by_role("button", name="Continue").click()
            assert "null" not in page.locator("#safety").inner_text()
            page.locator("#mine h2", has_text="Newcomer").wait_for()
            page.get_by_role("button", name="Sign out").click()
            page.get_by_role("button", name="Sign in").wait_for()
            assert problems == []


def test_one_button_runs_the_full_demo_and_reports_it():
    with sync_api.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except sync_api.Error:
            pytest.skip("No browser for Playwright. Run: python -m playwright install chromium")
        with browser, Session() as session:
            page = browser.new_page()
            problems = []
            page.on("console", lambda m: m.type == "error" and problems.append(m.text))
            page.on("pageerror", lambda error: problems.append(str(error)))
            session.operator.post("/api/papers")
            page.goto(f"{session.url}/#token={session.token}")
            page.locator(".stamp.ok").wait_for()
            page.get_by_role("link", name="Demo report").click()
            page.get_by_role("button", name="Run full demo").click()
            page.get_by_text("Step 1 of 4: Teamwork").wait_for()
            # A request form left open must not hide the work being watched
            page.get_by_role("link", name="Workspace", exact=True).click()
            page.get_by_role("button", name="New request").click()
            page.get_by_role("link", name="Demo report").click()
            page.get_by_role("link", name="Watch in the workspace").click()
            page.locator(".stages").wait_for()
            page.get_by_role("link", name="Demo report").click()
            page.get_by_role("button", name="Print or save as PDF").wait_for(timeout=120_000)
            teamwork = page.locator(".chapter", has_text="Teamwork")
            for did in ("Wrote the questions", "without the key", "Checked the syllabus"):
                teamwork.get_by_text(did).first.wait_for()
            bad_work = page.locator(".chapter", has_text="Bad work")
            bad_work.get_by_text("Hidden test questions caught it").wait_for()
            bad_work.get_by_text("Every attempt").click()
            bad_work.get_by_text("Joined with a score of 90").wait_for()
            assert page.locator(".chapter").count() == 4
            assert page.get_by_text("What happened to its reputation").count() == 3
            assert problems == []
