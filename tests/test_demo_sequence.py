"""Everything the demo video does, in order, on one server that keeps running."""
import time

from attacks import common
from invigilator.launcher import Session


def test_all_attacks_run_one_after_another_on_the_same_server(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    with Session() as network:
        paper = network.operator.post("/api/papers")["paper_id"]
        deadline = time.monotonic() + 30
        while (status := network.operator.get("/api/state", paper=paper)["paper"]["status"]
               ) != "released":
            assert time.monotonic() < deadline, (status, network.logs())
            time.sleep(0.2)
        reports = {name: common.run(name, mode="replay", url=network.url, token=network.token)
                   for name in common.ATTACKS}
        logs = network.logs()
        left = [a["claim"]["name"] for a in network.operator.get("/api/state")["agents"]
                if a["status"] == "active"
                and a["claim"]["name"].startswith(("Lazy", "Swift", "Trial"))]
    assert {name: r.outcome for name, r in reports.items()} == {
        "impersonation": "blocked", "fake-reviews": "blocked", "fake-skills": "blocked",
        "bad-work": "blocked", "good-trial": "blocked", "collusion": "blocked",
        "late-cheat": "partly got through", "stolen-key": "partly got through",
        "hidden-instructions": "partly got through",
        "rewrite-log": "partly got through", "two-accounts": "got through"}
    assert "now released with 0 of those wrong keys" in "\n".join(
        reports["late-cheat"].response), logs
    assert left == []  # finished cheats are offered no more work
