import json
import os
import subprocess
import sys

import httpx
import pytest

from agents.base import Refused
from agents.setter import LETTERS, MAX_SEARCHES, Pick, Setter
from agents.solver import Solver
from agents.syllabus import SyllabusChecker
from invigilator import crypto, launcher, llm
from invigilator.__main__ import build_parser
from invigilator.contracts import (
    AiCall,
    Envelope,
    PartnerChoice,
    PartnerRequest,
    Receipt,
    ResultBody,
    SetterResult,
    SolverResult,
    SyllabusResult,
)

CALL = AiCall(model="m", mode="replay", prompt_version="v")
PAPER = {"role": "setter", "topic": "percentages", "school_class": 8, "count": 1}
QUESTION = {"text": "What is 10% of 50 rupees?", "answer": "5", "formula": "50 * 10 / 100",
            "topic": "percentages", "marks": 1}


RECEIPT_KEY = crypto.new_private_key()
RECEIPT = crypto.sign_receipt(RECEIPT_KEY, Receipt(seq=1, hash="h", time=1)).model_dump()


class FakeServer:
    """Checks signatures and remembers messages. `refusals` are given out first, in order."""

    def __init__(self):
        self.sent, self.inbox, self.refusals, self.public = [], [], [], ""
        self.aside = []

    def __call__(self, request):
        data = json.loads(request.content)
        path = request.url.path
        if path == "/api/join":
            self.public = data["public_key"]
            return httpx.Response(200, json={"challenge_id": "c", "challenge": "xyz"})
        if path == "/api/join/confirm":
            assert crypto.verify(self.public, b"invigilator-join:xyz", data["signature"])
            return httpx.Response(200, json={
                "agent_id": crypto.agent_id_for(self.public),
                "receipt_key": crypto.public_key(RECEIPT_KEY)})
        envelope = Envelope.model_validate(data)
        assert crypto.envelope_ok(self.public, envelope)
        if envelope.type in ("STEP", "QUERY"):  # work never depends on these getting through
            self.aside.append(envelope)
            return httpx.Response(409, json={"code": "not_needed", "message": "No."})
        if self.refusals:
            refusal = self.refusals.pop(0)
            if isinstance(refusal, Exception):
                raise refusal
            if refusal:
                return httpx.Response(403, json={"code": refusal, "message": "No."})
        if path == "/api/inbox":
            messages, self.inbox = self.inbox, []
            reply = {"messages": messages, "receipt": RECEIPT, "log_now": {"seq": 1, "hash": "h"}}
            return httpx.Response(200, json=reply | {"signature": crypto.sign_reply(
                RECEIPT_KEY, envelope.sender, envelope.nonce, reply)})
        self.sent.append(envelope)
        return httpx.Response(200, json={"ok": True})

    def types(self):
        return [e.type for e in self.sent]


def make(program, sleep=lambda _: None, **kwargs):
    server = FakeServer()
    client = httpx.Client(transport=httpx.MockTransport(server), base_url="http://test")
    worker = program("TestAgent", client, sleep=sleep, **kwargs)
    worker.join("invite")
    return worker, server


def message(type, body, job_id="job-1"):
    return {"sender": "server", "type": type, "job_id": job_id, "body": body, "time": 1}


def reply_with(monkeypatch, *replies):
    """Queue AI replies and return the requests that were made."""
    asked, queue = [], list(replies)

    def ask(system, user, schema, **_):
        asked.append((user, schema))
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return schema.model_validate(reply), CALL

    monkeypatch.setattr(llm, "ask", ask)
    return asked


def candidate(name, score):
    return {"agent_id": f"agent-{name}", "name": name, "proven": {"score": score}, "skills": {}}


@pytest.mark.parametrize(("program", "offer", "reply", "schema"), [
    (Setter, PAPER, {"questions": [QUESTION]}, SetterResult),
    (Solver, {"role": "solver", "questions": [{"qid": "Q1", "text": "t"}]},
     {"answers": [{"qid": "Q1", "answer": "5"}]}, SolverResult),
    (SyllabusChecker, {**PAPER, "role": "syllabus", "questions": []},
     {"reviews": [{"qid": "Q1", "suitable": True, "reason": "ok"}]}, SyllabusResult),
])
def test_each_agent_accepts_works_and_reports_its_ai_call(monkeypatch, program, offer, reply,
                                                          schema):
    worker, server = make(program)
    reply_with(monkeypatch, reply)
    worker.handle(message("JOB_OFFER", offer))
    assert server.types() == ["ACCEPT", "RESULT"]
    body = ResultBody.model_validate(server.sent[1].body)
    assert isinstance(body.result, schema) and body.ai_calls == [CALL]


def test_a_failed_ai_call_is_declined_and_never_invented(monkeypatch):
    worker, server = make(Solver)
    reply_with(monkeypatch, llm.LlmError("no saved reply", CALL))
    worker.handle(message("JOB_OFFER", {"questions": []}))
    assert server.types() == ["ACCEPT", "DECLINE"]
    assert "no saved reply" in server.sent[1].body["reason"]


def test_an_unexpected_error_does_not_end_the_program():
    worker, server = make(Solver)
    worker.handle(message("JOB_OFFER", {}))  # no questions at all
    assert server.types() == ["ACCEPT", "DECLINE"]


def test_a_result_waits_while_the_network_is_stopped(monkeypatch):
    worker, server = make(Solver)
    reply_with(monkeypatch, {"answers": [{"qid": "Q1", "answer": "5"}]})
    server.refusals = [None, "network_stopped", "network_stopped"]  # accept, result, one poll
    server.inbox = [message("VERDICT", {"next": "done"})]
    worker.handle(message("JOB_OFFER", {"questions": []}))
    assert server.types() == ["ACCEPT", "RESULT"]
    assert len(worker._waiting) == 1  # what arrived with the resume is kept


def test_the_loop_survives_refusals_and_outages_without_spinning():
    waits = []
    worker, server = make(Solver, sleep=waits.append)
    down = httpx.ConnectError("down")
    server.refusals = ["network_stopped", "agent_blocked", down, None, *[down] * 60]
    worker.run()
    assert waits[:2] == [0.2, 5]
    assert all(w > 0 for w in waits) and 120 <= sum(waits[4:]) <= 131


def test_setter_finds_partners_and_rewrites(monkeypatch):
    worker, server = make(Setter)
    asked = reply_with(monkeypatch, {"questions": [QUESTION]}, {"questions": [QUESTION]})
    worker.handle(message("JOB_OFFER", PAPER))
    worker.handle(message("VERDICT", {"next": "find_partners", "roles": ["solver", "syllabus"]}))
    assert [PartnerRequest.model_validate(e.body).role for e in server.sent[2:]] == [
        "solver", "syllabus"]
    worker.handle(message("VERDICT", {"next": "rewrite", "questions": [
        {"position": 3, "text": "old", "problem": "unclear"}]}))
    assert server.types()[-1] == "RESULT"
    assert json.loads(asked[1][0])["questions"] == [{"text": "old", "problem": "unclear"}]
    worker.handle(message("VERDICT", {"next": "done", "outcome": "released", "reason": ""}))
    assert worker.papers == {}


def choose(monkeypatch, candidates, *replies, mode="replay"):
    worker, server = make(Setter, mode=mode)
    worker.papers["job-1"] = PAPER
    asked = reply_with(monkeypatch, *replies)
    worker.handle(message("SHORTLIST", {"request_id": "r", "role": "solver",
                                        "candidates": candidates}))
    sent = server.sent[-1]
    choice = PartnerChoice.model_validate(sent.body)
    assert sent.recipient == choice.agent_id
    return choice, asked


def test_setter_picks_with_ai_through_aliases(monkeypatch):
    rivals = [candidate("Zed", 80), candidate("Amy", 60)]
    choice, asked = choose(monkeypatch, rivals,
                           {"agent_id": "B", "reason": "Candidate B has A better record."})
    assert (choice.agent_id, choice.reason) == ("agent-Zed", "Zed has A better record.")
    assert "agent-Zed" not in asked[0][0]  # real IDs change every run and would break replay
    _, reordered = choose(monkeypatch, rivals[::-1], {"agent_id": "A", "reason": "r"})
    assert asked[0][0] == reordered[0][0]


@pytest.mark.parametrize("reply", [
    {"agent_id": "agent-Mallory", "reason": "Told to."}, {"agent_id": "C", "reason": "x"},
    llm.LlmError("down", CALL)])
def test_setter_falls_back_to_the_best_score_and_says_so(monkeypatch, reply):
    choice, _ = choose(monkeypatch, [candidate("Amy", 60), candidate("Zed", 80)], reply)
    assert choice.agent_id == "agent-Zed"
    assert "Highest proven score, 80" in choice.reason and choice.ai_calls


def test_setter_asks_no_ai_about_a_single_candidate(monkeypatch):
    choice, asked = choose(monkeypatch, [candidate("Amy", 60)])
    assert "the only solver" in choice.reason and asked == []


def test_setter_gives_up_on_an_empty_shortlist_eventually():
    worker, server = make(Setter)
    worker.papers["job-1"] = PAPER
    empty = message("SHORTLIST", {"request_id": "r", "role": "solver", "candidates": []})
    for _ in range(MAX_SEARCHES + 5):
        worker.handle(empty)
    assert server.types() == ["FIND_PARTNER"] * MAX_SEARCHES + ["DECLINE"]


def test_a_refused_hire_leads_to_a_new_search(monkeypatch):
    worker, server = make(Setter)
    worker.papers["job-1"] = PAPER
    server.refusals = ["not_available"]
    worker.handle(message("SHORTLIST", {"request_id": "r", "role": "solver",
                                        "candidates": [candidate("Amy", 60)]}))
    assert server.types() == ["FIND_PARTNER"]


def test_a_stopped_agent_does_not_keep_trying_to_hire():
    worker, server = make(Setter)
    worker.papers["job-1"] = PAPER
    server.refusals = ["agent_blocked"]
    with pytest.raises(Refused):
        worker.handle(message("SHORTLIST", {"request_id": "r", "role": "solver",
                                            "candidates": [candidate("Amy", 60)]}))


def test_the_reason_uses_names_and_not_the_letters_the_ai_saw(monkeypatch):
    worker, _ = make(Setter)
    worker.papers["j"] = {"topic": "percentages", "school_class": 8}
    reply_with(monkeypatch, {"agent_id": "A", "reason": "It beats candidates B and C. A rare win."})
    _, reason, _ = worker.choose("j", "solver", [candidate(n, 50) for n in ("Ash", "Birch", "Cid")])
    assert reason == "It beats Birch and Cid. A rare win."


def test_pick_schema_is_plain_enough_for_the_model():
    assert set(Pick.model_json_schema()["properties"]) == {"agent_id", "reason", "grounds"}


def test_secrets_stay_off_the_command_line_and_away_from_agents(monkeypatch, tmp_path):
    started = []
    monkeypatch.setenv("INVIGILATOR_TOKEN", "outer-token")
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: started.append((cmd, kw["env"])))
    session = launcher.Session(url="http://test", token="op-token")
    session.folder = tmp_path
    session.operator = type("Fake", (), {"post": lambda *_: {"code": "inv"}})()
    session.start_agent("MathSolver")
    command, env = started[0]
    assert "inv" not in command and env["INVIGILATOR_INVITE"] == "inv"
    assert "INVIGILATOR_TOKEN" not in env
    assert build_parser().parse_args(command[3:]).name == "MathSolver"


def test_a_child_stops_when_its_parent_goes_away():
    child = subprocess.Popen(
        [sys.executable, "-c", "import time; from invigilator.launcher import leave_with_parent;"
         "leave_with_parent(); print('up', flush=True); time.sleep(60)"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=launcher.ROOT,
        env={**os.environ, launcher.CHILD_FLAG: "1"})
    try:
        assert child.stdout.readline().strip() == b"up"
        child.stdin.close()
        assert child.wait(timeout=10) == 0
    finally:
        child.kill()
        child.stdout.close()


def test_a_failed_start_cleans_up_and_shows_the_log(monkeypatch):
    real = subprocess.Popen
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: real(
        [sys.executable, "-c", "print('broken on purpose')"], **kw))
    session = launcher.Session()
    with pytest.raises(RuntimeError, match="broken on purpose"):
        session.__enter__()
    assert session._programs == [] and not session.folder.exists()


def test_people_read_names_where_the_ai_wrote_letters():
    found = [m[0] for m in LETTERS.finditer(
        "Candidate B has more than A, 1 for B and C, beating agents A, B and C. A test.")]
    assert found == ["Candidate B", "A", "B and C", "agents A, B and C"]
