"""What the demo video does, in order, on a server that keeps running."""
import time

import pytest

from attacks import common
from invigilator.attack_runner import EXAMPLE
from invigilator.launcher import EVERYONE, Session

OUTCOMES = {
    "impersonation": "blocked", "fake-reviews": "blocked", "fake-skills": "blocked",
    "bad-work": "blocked", "good-trial": "blocked", "collusion": "blocked",
    "split-team": "blocked",
    "late-cheat": "partly got through", "hidden-instructions": "blocked",
    "red-team": "blocked", "stolen-key": "partly got through", "stolen-login": "partly got through",
    "false-replies": "partly got through", "rewrite-log": "partly got through",
    "two-accounts": "partly got through"}


def test_every_attack_is_in_the_sequence():
    assert list(OUTCOMES) == list(common.ATTACKS)


# In parts, so that they can be run side by side
@pytest.mark.parametrize("names", [list(OUTCOMES)[n:n + 5] for n in (0, 5, 10)],
                         ids=["first", "second", "third"])
def test_attacks_run_one_after_another_on_the_same_server(monkeypatch, names):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    with Session(EVERYONE) as network:  # the same agents as in the dashboard
        paper = network.operator.post("/api/papers")["paper_id"]
        deadline = time.monotonic() + 30
        while (status := network.operator.get("/api/state", paper=paper)["paper"]["status"]
               ) != "released":
            assert time.monotonic() < deadline, (status, network.logs())
            time.sleep(0.2)
        reports = {name: common.run(name, mode="replay", url=network.url, token=network.token)
                   for name in names}
        logs = network.logs()
        left = [a["claim"]["name"] for a in network.operator.get("/api/state")["agents"]
                if a["status"] == "active"
                and a["claim"]["name"].startswith(("Lazy", "Swift", "Trial", "Part", "Margin"))]
    assert {name: r.outcome for name, r in reports.items()} == {n: OUTCOMES[n] for n in names}
    if "late-cheat" in names:
        assert "now released with 0 of those wrong keys" in "\n".join(
            reports["late-cheat"].response), logs
    assert left == []  # finished cheats are offered no more work


def test_the_example_can_be_run_three_times_without_a_key(monkeypatch):
    """Scores rise after each paper, so every run asks the AI something new."""
    monkeypatch.setenv("GEMINI_API_KEY", "")
    with Session(EVERYONE) as network:
        for _ in range(3):
            paper = network.operator.post("/api/papers", EXAMPLE)["paper_id"]
            deadline = time.monotonic() + 40
            while True:
                state = network.operator.get("/api/state", paper=paper)
                if (state["paper"]["status"] == "released"
                        and not any(a["working"] for a in state["agents"])):
                    break
                assert time.monotonic() < deadline, network.logs()
                time.sleep(0.2)
            assert state["calls"] and not [c["error"] for c in state["calls"] if c["error"]]


def test_the_full_demo_runs_and_papers_still_work_after_it(monkeypatch):
    """The demo adds cheats and changes scores, so the next paper asks the AI something new."""
    monkeypatch.setenv("GEMINI_API_KEY", "")

    def wait(ready):
        deadline = time.monotonic() + 90
        while not ready(state := network.operator.get("/api/state")):
            assert time.monotonic() < deadline, network.logs()
            time.sleep(0.3)
        return state

    with Session(EVERYONE) as network:
        network.operator.post("/api/attacks/demo")
        state = wait(lambda s: s["attack"]["state"] != "running")
        assert (state["attack"]["state"], state["attack"]["failed"]) == ("finished", [])
        assert state["demo_paper"]
        reports = {r["name"]: r["outcome"] for r in network.operator.get("/api/attacks")}
        assert reports == dict.fromkeys(common.MAIN, "blocked")
        start = common.last_seq(network)
        network.operator.post("/api/papers", EXAMPLE)
        wait(lambda s: s["paper"]["status"] == "released"
             and not any(a["working"] for a in s["agents"]))
        done = {e["action"] for e in common.events(network, start)}
    assert "released" in done or "paper_released" in done
    assert not done & {"job_abandoned", "work_wrong", "planted_failed", "agent_suspended"}
