"""The file people download must work by itself against the real server."""
import importlib.util
import json
from pathlib import Path

import pytest

from invigilator.db import Store
from tests.test_accounts import MADE_UP, signed_in
from tests.test_app import serve

FILE = Path(__file__).resolve().parent.parent / "web" / "starter_agent.py"


@pytest.fixture
def starter():
    spec = importlib.util.spec_from_file_location("starter_agent", FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_it_needs_nothing_from_this_project():
    assert "invigilator import" not in FILE.read_text("utf-8")


def test_it_joins_proves_its_skills_and_notices_a_changed_log(starter, tmp_path, monkeypatch,
                                                              capsys):
    server = serve(Store())
    store, owner = server.app.state.store, signed_in(server)

    def approve(_):
        code = store.one("SELECT code FROM waiting")["code"]
        assert server.post("/api/me/approve", json={"code": code, "password": MADE_UP},
                           headers=owner).is_success

    monkeypatch.setattr(starter.time, "sleep", approve)
    agent = starter.Agent(server, tmp_path)
    agent.join("My Solver")
    assert agent.poll() == []

    assert server.post(f"/api/me/agents/{agent.id}/audition", headers=owner).is_success
    [offer] = agent.poll()
    secret = json.loads(store.one("SELECT secret FROM jobs")["secret"])
    key = {q["text"]: secret["key"][q["qid"]][0] for q in offer["body"]["questions"]}
    monkeypatch.setattr(starter, "solve", key.get)
    agent.handle(offer)
    [mine] = server.get("/api/me", headers=owner).json()["agents"]
    assert len(key) == 25 and all(skill["verified"] for skill in mine["agent"]["skills"])

    # A restart uses the same key and the receipts it kept
    again = starter.Agent(server, tmp_path)
    assert again.id == agent.id and again.kept()
    with pytest.raises(starter.Refused, match="a moment ago"):
        again.poll()
    store.run("UPDATE agents SET last_seen = 0")  # the closed program has been quiet
    store.run("DELETE FROM rival_runs")
    again.poll()
    assert "WARNING" not in capsys.readouterr().out
    store.run("UPDATE event_hashes SET hash = 'rebuilt'")
    again.poll()
    assert "changed its log" in capsys.readouterr().out


def test_without_a_key_it_says_unclear_and_never_guesses(starter, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert starter.solve("What is 10% of 50?") == "unclear"
