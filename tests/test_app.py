"""The HTTP side: who may call what, and what a person can stop."""
import io
import threading
import time

import pytest
from fastapi.testclient import TestClient

from agents.base import Agent, Refused
from agents.setter import Setter
from agents.solver import Solver
from agents.syllabus import SyllabusChecker
from attacks.common import ATTACKS
from invigilator import attack_runner
from invigilator.app import create_app
from invigilator.contracts import Action, NetworkError, Question, SetterResult, Skill
from invigilator.db import Store

TOKEN = "operator-token-for-tests"
OPERATOR = {"X-Operator-Token": TOKEN}
WHY = {"reason": "testing"}


def serve(store: Store) -> TestClient:
    app = create_app(store, mode="replay", demo=False, operator_token=TOKEN)
    app.state.store = store
    return TestClient(app)


@pytest.fixture
def server() -> TestClient:
    return serve(Store())


def join(server: TestClient, program: type[Agent], name: str) -> Agent:
    code = server.post("/api/invites", json={"owner": f"{name} Ltd"}, headers=OPERATOR)
    agent = program(name, server)
    agent.join(code.json()["code"])
    server.app.state.store.log(Action.AUDITION_MARKED, agent_id=agent.agent_id,
                               data={"skills": {skill: [5, 5] for skill in Skill}})
    return agent


def state(server: TestClient) -> dict:
    return server.get("/api/state", headers=OPERATOR).json()


def refused(call, *args) -> str:
    with pytest.raises(Refused) as error:
        call(*args)
    return error.value.code


def operator_routes() -> list[tuple[str, str]]:
    """Read from the app itself, so a new route cannot be forgotten here."""
    app = create_app(Store(), mode="replay", demo=False, operator_token=TOKEN)
    for_agents = {"/api/join", "/api/join/confirm", "/api/join/waiting", "/api/messages",
                  "/api/inbox"}
    return [(method, path) for path, methods in _api_paths(app.routes) for method in methods
            if path not in for_agents and not path.startswith(("/api/me/", "/api/account/"))
            and path != "/api/me"]  # those are for owners: see test_accounts


def _api_paths(routes):
    for route in routes:
        if included := getattr(route, "original_router", None):  # how FastAPI nests a router
            yield from _api_paths(included.routes)
        elif (getattr(route, "path", None) or "").startswith("/api"):
            yield route.path, sorted(route.methods)


ROUTES = operator_routes()


def test_the_route_list_is_complete():
    paths = {path for _, path in ROUTES}
    assert {"/api/state", "/api/papers", "/api/stop", "/api/resume", "/api/invites",
            "/api/questions/{question_id}/trace", "/api/agents/{agent_id}/stop"} <= paths


@pytest.mark.parametrize(("method", "path"), ROUTES)
@pytest.mark.parametrize("headers", [{}, {"X-Operator-Token": "wrong"}, {"X-Operator-Token": ""}])
def test_operator_routes_need_the_token(server, method, path, headers):
    reply = server.request(method, path.replace("{", "").replace("}", ""), headers=headers,
                           json=None if method == "GET" else {})
    assert reply.status_code == 401
    assert reply.json() == {"code": "not_operator",
                            "message": "The operator token is missing or wrong."}


def test_pages_carry_security_headers(server):
    for path in ("/", "/main.js", "/api/state"):
        headers = server.get(path).headers
        assert headers["Content-Security-Policy"].startswith("default-src 'self'")
        assert headers["X-Content-Type-Options"] == "nosniff"
        assert headers["Cache-Control"] == "no-store"


def test_oversized_and_unsized_requests_are_refused(server):
    big = server.post("/api/messages", content=b"x" * 100_001)
    unsized = server.post("/api/messages", content=iter([b"{}"]))
    assert big.status_code == unsized.status_code == 413
    assert big.json()["code"] == "too_large"


def test_errors_have_one_shape(server):
    for reply in (server.post("/api/join", json={}),
                  server.get("/api/agents/nobody", headers=OPERATOR),
                  server.post("/api/papers", json={"count": 99}, headers=OPERATOR),
                  server.post("/api/attacks/rm", headers=OPERATOR)):
        assert reply.status_code in (404, 422) and set(reply.json()) == {"code", "message"}


@pytest.mark.parametrize("path", ["/api/messages", "/api/inbox"])
def test_agent_routes_need_a_real_signature(server, path):
    solver = join(server, Solver, "Solver One")
    envelope = solver.seal("POLL" if path.endswith("inbox") else "ACCEPT", {})
    for change in ({"signature": ""}, {"body": {"changed": True}}, {"sender": "nobody"}):
        assert server.post(path, json=envelope | change).status_code == 401
    assert server.post(path, json={"sender": solver.agent_id}).status_code == 422


def test_stopping_and_resuming_one_agent(server):
    one, two = join(server, Solver, "Solver One"), join(server, Solver, "Second")
    assert server.post(f"/api/agents/{one.agent_id}/stop", json=WHY, headers=OPERATOR).is_success
    assert refused(one.poll) == "agent_blocked" and two.poll() == []
    log = [(e["action"], e["agent_id"], e["reason"]) for e in state(server)["events"]]
    assert ("agent_stopped", one.agent_id, "testing") in log
    server.post(f"/api/agents/{one.agent_id}/resume", json=WHY, headers=OPERATOR)
    assert one.poll() == []


def test_stopping_needs_a_reason(server):
    assert server.post("/api/stop", json={}, headers=OPERATOR).status_code == 422
    assert state(server)["paused"] is False


def test_stopping_everything_survives_a_restart(tmp_path):
    store = Store(tmp_path / "network.db")
    server = serve(store)
    solver = join(server, Solver, "Solver One")
    server.post("/api/stop", json=WHY, headers=OPERATOR)
    store.close()

    server = solver.client = serve(Store(tmp_path / "network.db"))
    assert state(server)["paused"] is True
    assert refused(solver.poll) == "network_stopped"
    assert server.post("/api/papers", json={}, headers=OPERATOR).status_code == 423
    server.post("/api/resume", json=WHY, headers=OPERATOR)
    assert solver.poll() == []


def test_no_answer_ever_reaches_an_agent_that_checks_the_paper(server):
    setter = join(server, Setter, "Writer")
    partners = [join(server, Solver, "Solver One"), join(server, SyllabusChecker, "Desk")]
    server.post("/api/papers", json={"count": 1}, headers=OPERATOR)
    [offer] = setter.poll()
    job = offer["job_id"]
    setter.send("ACCEPT", {}, job)
    setter.send_result(job, SetterResult(questions=[Question(
        text="A club has 14626 members and 50% vote. How many vote?", answer="7313",
        formula="14626 * 50 / 100", topic="percentages", marks=1)]), [])
    setter.papers[job] = {"topic": "percentages", "school_class": 8, "count": 1}
    received = []

    def keep(reply):
        received.append(reply.read().decode())

    for message in setter.poll():  # it looks for partners, so two jobs go on the board
        setter.handle(message)
    server.event_hooks["response"] = [keep]
    for partner in partners:
        [opening] = partner.poll()
        partner.handle(opening)
    server.event_hooks["response"] = []
    for message in setter.poll():  # the shortlists
        setter.handle(message)
    server.event_hooks["response"] = [keep]
    for partner in partners:
        [work] = partner.poll()
        assert "14626 members" in str(work)
        partner.send("ACCEPT", {}, work["job_id"])
        for method, path in ROUTES:
            server.request(method, path, json=None if method == "GET" else {})
    assert received and not any("7313" in text or "50 / 100" in text for text in received)
    assert "7313" in server.get("/api/state", headers=OPERATOR).text  # the operator does see it


def test_the_audit_log_shows_points_and_links_and_only_what_is_new(server):
    solver = join(server, Solver, "Solver One")
    store = server.app.state.store
    ids = {"agent_id": solver.agent_id, "job_id": "j1"}
    store.log(Action.JOB_PASSED, **ids, data={"kind": "full", "requester_id": "human",
              "requester_owner": "human", "requester_trusted": True})
    log = server.get("/api/log", headers=OPERATOR).json()
    assert [(e["event"]["action"], e["change"], e["score"]) for e in log["events"]] == [
        ("joined", 0, None), ("audition_marked", 0, None), ("job_passed", 5, 15)]
    assert log["events"][-1]["hash"] == store.check_log()[1]
    newest = log["events"][-1]["event"]["seq"]
    assert server.get(f"/api/log?after={newest}", headers=OPERATOR).json()["events"] == []
    assert server.get("/api/log").status_code == 401


class Program:
    """Stands in for an attack program."""

    def __init__(self, command, **_):
        self.name, self.stdin = command[4], io.BytesIO()
        self.over = threading.Event()
        PROGRAMS.append(self)

    def wait(self):
        self.over.wait(5)
        return self.name == "bad-work"  # this one fails

    def terminate(self):
        self.over.set()


PROGRAMS: list[Program] = []


def wait_until(check):
    deadline = time.monotonic() + 5
    while not check():
        assert time.monotonic() < deadline
        time.sleep(0.01)


def test_all_attacks_run_in_turn_and_a_failure_does_not_stop_the_rest(monkeypatch):
    PROGRAMS.clear()
    monkeypatch.setattr(attack_runner.subprocess, "Popen", Program)
    runner = attack_runner.AttackRunner("replay", "token")
    runner.start("all", "url")
    with pytest.raises(NetworkError, match="Wait for the current attack"):
        runner.start("collusion", "url")
    for n, name in enumerate(ATTACKS):
        wait_until(lambda n=n: len(PROGRAMS) > n)
        assert (runner.state().name, runner.state().done, runner.state().total) == (
            name, n, len(ATTACKS))
        PROGRAMS[n].over.set()
    wait_until(lambda: runner.state().state != "running")
    assert (runner.state().state, runner.state().failed) == ("failed", ["bad-work"])


def test_a_surprise_attack_keeps_its_name_until_it_ends(monkeypatch):
    PROGRAMS.clear()
    monkeypatch.setattr(attack_runner.subprocess, "Popen", Program)
    runner = attack_runner.AttackRunner("replay", "token")
    runner.start("surprise", "url")
    wait_until(lambda: PROGRAMS)
    assert (runner.state().name, runner.state().surprise) == ("", True)
    PROGRAMS[0].over.set()
    wait_until(lambda: runner.state().state != "running")
    assert runner.state().name == PROGRAMS[0].name


def test_closing_the_server_ends_the_whole_queue(monkeypatch):
    PROGRAMS.clear()
    monkeypatch.setattr(attack_runner.subprocess, "Popen", Program)
    runner = attack_runner.AttackRunner("replay", "token")
    runner.start("all", "url")
    wait_until(lambda: PROGRAMS)
    runner.stop()
    assert len(PROGRAMS) == 1


def test_the_three_required_attacks_run_with_one_click(monkeypatch):
    PROGRAMS.clear()
    monkeypatch.setattr(attack_runner.subprocess, "Popen", Program)
    runner = attack_runner.AttackRunner("replay", "token")
    runner.start("main", "url")
    for n in range(3):
        wait_until(lambda n=n: len(PROGRAMS) > n)
        PROGRAMS[n].over.set()
    wait_until(lambda: runner.state().state != "running")
    assert [p.name for p in PROGRAMS] == ["impersonation", "fake-reviews", "bad-work"]


def test_the_full_demo_makes_a_paper_before_the_three_attacks(monkeypatch):
    PROGRAMS.clear()
    monkeypatch.setattr(attack_runner.subprocess, "Popen", Program)
    runner = attack_runner.AttackRunner("replay", "token")
    order = []
    monkeypatch.setattr(runner, "_teamwork", lambda url: order.append(len(PROGRAMS)) or True)
    runner.start("demo", "url")
    for n in range(3):
        wait_until(lambda n=n: len(PROGRAMS) > n)
        PROGRAMS[n].over.set()
    wait_until(lambda: runner.state().state != "running")
    assert order == [0] and runner.state().demo and runner.state().total == 4
    assert [p.name for p in PROGRAMS] == ["impersonation", "fake-reviews", "bad-work"]


def test_a_demo_whose_server_does_not_answer_reports_that_step_as_failed():
    runner = attack_runner.AttackRunner("replay", "token")
    assert runner._teamwork("http://127.0.0.1:9") is False
