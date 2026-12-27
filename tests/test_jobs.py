"""Runs whole papers with scripted agents, so every branch is tested without AI."""
import random
from fractions import Fraction

import pytest

from invigilator import crypto, dashboard, postoffice, registry, reputation
from invigilator.contracts import (
    Action,
    AgentStatus,
    CardClaim,
    Envelope,
    NetworkError,
    PaperRequest,
    Skill,
)
from invigilator.db import Store, now_ms
from invigilator.jobs import OFFER_MS, WORK_MS, Network


class World:
    """A network plus scripted agents that know the right answers."""

    def __init__(self, solvers=("Good",), wrong=None, automatic=False):
        self.store, self.wrong = Store(), wrong or {}
        self.net = Network(self.store)
        self.net.recall.automatic = automatic  # most tests here are about earlier checks
        # These agents have no opinions and never apply. See test_discussion.py and test_board.py
        self.net.discussions.on = self.net.board.on = False
        self.ids, self.answers, self.seen, self.setter_problem = {}, {}, [], None
        self.keys = {}
        for name, role in [("Writer", "setter"), ("Desk", "syllabus"),
                           *((s, "solver") for s in solvers)]:
            self.join(name, role)

    def join(self, name, role, owner=None, score=40, proven=True):
        key = crypto.new_private_key()
        claim = CardClaim(name=name, role=role, description="d", skills=["percentages"],
                          classes=[8], model="scripted")
        public = crypto.public_key(key)
        start = registry.begin_join(self.store, public, registry.create_invite(
            self.store, owner or f"{name} Ltd"), claim)
        agent_id = registry.confirm_join(self.store, start["challenge_id"], crypto.sign(
            key, registry.JOIN_PREFIX + start["challenge"].encode()))
        self.ids[name], self.keys[agent_id] = agent_id, key
        if proven:
            self.store.log(Action.AUDITION_MARKED, agent_id=agent_id, origin="seed",
                           data={"skills": {skill: [5, 5] for skill in Skill}})
        for n in range((score - 10) // 5):
            self.store.log(Action.JOB_PASSED, agent_id=agent_id, job_id=f"seed-{name}-{n}",
                           origin="seed", data={"kind": "full", "requester_id": "x",
                                                "requester_owner": f"past {n // 4}",
                                                "requester_trusted": True})
        return agent_id

    def say(self, agent_id, type, job_id="", body=None, to="server"):
        envelope = crypto.seal(self.keys[agent_id], Envelope(
            sender=agent_id, recipient=to, type=type, job_id=job_id, body=body or {},
            time=now_ms(), nonce=crypto.new_private_key()[:20]))
        self.net.handle(envelope, postoffice.receive(self.store, envelope))

    def questions(self, count):
        out = []
        for _ in range(count):
            n = len(self.answers) + 1
            text = f"What is 10% of {n * 100} rupees, question {n}?"
            self.answers[text] = str(n * 10)
            out.append({"text": text, "answer": str(n * 10), "formula": f"{n * 100} * 10 / 100",
                        "topic": "percentages", "marks": 1})
        if self.setter_problem:
            out[0] |= self.setter_problem
            self.setter_problem = None
        return out

    def solve(self, name, question):
        text = question["text"]
        right = self.answers.get(text) or self.planted(text)
        return self.wrong.get(name, lambda t, r: r)(text, right)

    def planted(self, text):
        for job in self.store.all("SELECT secret FROM jobs WHERE role = 'solver'"):
            import json
            secret = json.loads(job["secret"])
            for qid, known in secret["texts"].items():
                if known == text:
                    return secret["planted"][qid]
        raise AssertionError("a solver saw a question nobody wrote")

    def step(self):
        """Let every agent answer its waiting messages. False once everyone is quiet."""
        busy = False
        for name, agent_id in list(self.ids.items()):
            for m in postoffice.collect(self.store, agent_id):
                busy = True
                self.react(name, agent_id, m)
        return busy

    def react(self, name, agent_id, m):
        body, job = m["body"], m["job_id"]
        if m["type"] == "JOB_OFFER":
            self.say(agent_id, "ACCEPT", job)
            if body["role"] == "setter":
                need = len(body.get("rewrite", [])) or body["count"]
                result = {"questions": self.questions(need)}
            elif body["role"] == "solver":
                self.seen.append(body)
                result = {"answers": [{"qid": q["qid"], "answer": self.solve(name, q)}
                                      for q in body["questions"]]}
            else:
                result = {"reviews": [{"qid": q["qid"], "suitable": q["text"] in self.answers,
                                       "reason": "ok"} for q in body["questions"]]}
            self.say(agent_id, "RESULT", job, {"result": result})
        elif m["type"] == "SHORTLIST" and body["candidates"]:
            pick = max(body["candidates"], key=lambda c: c["proven"]["score"])["agent_id"]
            self.say(agent_id, "JOB_OFFER", job, {
                "request_id": body["request_id"], "agent_id": pick, "reason": "best"}, to=pick)
        elif body.get("next") == "find_partners":
            for role in body["roles"]:
                self.say(agent_id, "FIND_PARTNER", job,
                         {"role": role, "skill": "percentages", "school_class": 8})
        elif body.get("next") == "rewrite":
            self.say(agent_id, "RESULT", job,
                     {"result": {"questions": self.questions(len(body["questions"]))}})

    def run(self, count=10):
        paper_id = self.net.request_paper(PaperRequest(count=count))
        self.finish()
        return paper_id

    def finish(self):
        for _ in range(60):
            if not self.step():
                return
        raise AssertionError("the network never settled")

    def status(self, paper_id):
        return self.store.one("SELECT status FROM papers WHERE paper_id = ?", paper_id)["status"]

    def score(self, name):
        return reputation.score(self.store, self.ids[name])

    def count(self, action, name=None):
        return sum(e.action == action and (name is None or e.agent_id == self.ids[name])
                   for e in self.store.events())


def always_wrong(text, right):
    return str(Fraction(right) + 1)


def wrong_on_real(text, right):
    return str(Fraction(right) + 1) if "question 3?" in text else right


def wrong_three_times(text, right):
    return str(Fraction(right) + 1) if any(
        f"question {n}?" in text for n in (3, 4, 5)) else right


def test_three_agents_finish_a_paper_and_all_earn_points():
    w = World()
    paper = w.run()
    assert w.status(paper) == "released"
    assert [w.score(n) for n in ("Writer", "Good", "Desk")] == [45, 45, 45]
    questions = dashboard.state(w.store, "replay", 0).paper.questions
    assert len(questions) == 10 and {q.status for q in questions} == {"approved"}


def test_solver_gets_wording_only_with_planted_questions_mixed_in():
    w = World()
    w.run()
    [offer] = w.seen
    assert len(offer["questions"]) == 12
    assert all(set(q) == {"qid", "text"} for q in offer["questions"])


def test_bad_solver_is_suspended_replaced_and_the_paper_still_finishes():
    w = World(["Lazy", "Good"], {"Lazy": always_wrong})
    w.store.log(Action.PLANTED_PASSED, agent_id=w.ids["Good"])
    for n in range(4):  # make the cheat the more attractive choice
        w.store.log(Action.JOB_PASSED, agent_id=w.ids["Lazy"], job_id=f"x{n}", data={
            "kind": "full", "requester_id": "x", "requester_owner": "z",
            "requester_trusted": True})
    paper = w.run()
    assert w.status(paper) == "released"
    assert registry.get(w.store, w.ids["Lazy"])["status"] == AgentStatus.SUSPENDED
    assert w.score("Lazy") == 10 and w.score("Good") == 45


@pytest.mark.parametrize("wrong, cost", [(wrong_on_real, 0), (wrong_three_times, 15)])
def test_second_solver_shows_the_first_was_wrong(wrong, cost):
    w = World(["AAA", "Good"], {"AAA": wrong})
    w.store.log(Action.JOB_PASSED, agent_id=w.ids["AAA"], job_id="x", data={
        "kind": "full", "requester_id": "x", "requester_owner": "z", "requester_trusted": True})
    before = w.score("AAA")
    paper = w.run()
    assert w.status(paper) == "released"
    assert w.score("AAA") == before - cost and w.score("Good") == 45
    assert len(w.seen[1]["questions"]) == (5 if cost else 3)  # the disputed ones and two planted


def test_unsettled_dispute_drops_the_question_without_a_penalty():
    w = World(["Odd"], {"Odd": wrong_on_real})
    paper = w.run()
    assert w.status(paper) == "released"
    assert w.count(Action.QUESTION_REPLACED) == 1 and w.count(Action.WORK_WRONG) == 0


def test_saying_unclear_is_honest_and_costs_nothing():
    w = World(["AAA", "Good"], {"AAA": lambda t, r: "unclear" if "question 3?" in t else r})
    w.store.log(Action.JOB_PASSED, agent_id=w.ids["AAA"], job_id="x", data={
        "kind": "full", "requester_id": "x", "requester_owner": "z", "requester_trusted": True})
    assert w.status(w.run()) == "released"
    assert w.count(Action.WORK_WRONG) == 0


def test_setter_with_one_wrong_answer_must_rewrite_and_goes_unpaid():
    w = World()
    w.setter_problem = {"answer": "999"}
    paper = w.run()
    assert w.status(paper) == "released"
    assert w.count(Action.WORK_WRONG, "Writer") == 1 and w.score("Writer") == 40


def test_repeated_question_is_rewritten_without_a_penalty():
    w = World()
    first = w.questions(1)[0]
    w.answers.clear()
    w.setter_problem = first
    paper = w.net.request_paper(PaperRequest(count=2))
    w.finish()
    assert w.status(paper) == "released"


def test_never_ending_rewrites_fail_the_paper():
    w = World()
    normal = w.questions
    w.questions = lambda n: [q | {"answer": "7"} for q in normal(n)]
    paper = w.run()
    assert w.status(paper) == "failed"
    assert w.store.all("SELECT 1 FROM jobs WHERE status IN ('offered', 'working')") == []


def test_setter_cannot_hire_outside_the_shortlist_or_reuse_one():
    w = World()
    paper = w.net.request_paper(PaperRequest())
    writer = w.ids["Writer"]
    [offer] = postoffice.collect(w.store, writer)
    w.react("Writer", writer, offer)
    w.react("Writer", writer, postoffice.collect(w.store, writer)[0])
    lists = postoffice.collect(w.store, writer)
    job, body = lists[0]["job_id"], lists[0]["body"]
    friend = w.ids["Desk"]
    with pytest.raises(NetworkError) as refused:
        w.say(writer, "JOB_OFFER", job, {"request_id": body["request_id"], "agent_id": friend,
                                         "reason": "my friend"}, to=friend)
    assert refused.value.code == "not_on_shortlist"
    w.react("Writer", writer, lists[0])
    with pytest.raises(NetworkError) as refused:
        w.react("Writer", writer, lists[0])
    assert refused.value.code == "bad_request_id"
    w.react("Writer", writer, lists[1])
    w.finish()
    assert w.status(paper) == "released"


def test_incomplete_result_is_refused_and_can_be_sent_again():
    w = World()
    w.net.request_paper(PaperRequest())
    with pytest.raises(NetworkError) as refused:
        w.react("Writer", w.ids["Writer"], {
            "type": "JOB_OFFER", "job_id": "paper-1-setter-1",
            "body": {"role": "setter", "count": 9}})
    assert refused.value.code == "wrong_count"


def test_agent_that_goes_quiet_loses_points_and_is_replaced():
    w = World(["Sleepy", "Good"])
    paper = w.net.request_paper(PaperRequest())
    w.store.log(Action.JOB_PASSED, agent_id=w.ids["Sleepy"], job_id="x", data={
        "kind": "full", "requester_id": "x", "requester_owner": "z", "requester_trusted": True})
    sleepy = w.ids.pop("Sleepy")
    w.finish()
    [offer] = postoffice.collect(w.store, sleepy)
    w.say(sleepy, "ACCEPT", offer["job_id"])
    w.store.run("UPDATE jobs SET deadline = 0 WHERE job_id = ?", offer["job_id"])
    w.net.tick()
    w.finish()
    assert w.status(paper) == "released"
    assert reputation.score(w.store, sleepy) == 40  # 45, less 5 for not delivering


def test_unanswered_offer_moves_on_without_a_penalty():
    w = World(["Good"])
    w.join("Spare", "setter", score=60)
    paper = w.net.request_paper(PaperRequest())
    w.ids.pop("Spare")
    w.net.tick(now_ms() + OFFER_MS + 1)
    w.finish()
    assert w.status(paper) == "released" and w.count(Action.JOB_ABANDONED) == 0


def test_stopping_an_agent_mid_job_hands_its_work_over():
    w = World(["First", "Good"])
    w.store.log(Action.JOB_PASSED, agent_id=w.ids["First"], job_id="x", data={
        "kind": "full", "requester_id": "x", "requester_owner": "z", "requester_trusted": True})
    paper = w.net.request_paper(PaperRequest())
    first = w.ids.pop("First")
    w.finish()
    [offer] = postoffice.collect(w.store, first)
    w.say(first, "ACCEPT", offer["job_id"])
    registry.stop(w.store, first, "testing")
    w.net.tick()
    w.finish()
    assert w.status(paper) == "released"
    assert reputation.score(w.store, first) == 45  # being stopped is not a fault


def test_nothing_times_out_while_the_network_is_stopped():
    w = World()
    w.net.request_paper(PaperRequest())
    w.store.set_setting("paused", "1")
    w.net.tick(now_ms() + 10 * WORK_MS)
    assert w.store.one("SELECT status FROM jobs")["status"] == "offered"
    with pytest.raises(NetworkError):
        w.net.request_paper(PaperRequest())


def test_new_agents_get_small_papers_only():
    w = World([])
    w.join("Newbie", "solver", score=10)
    small = w.net.request_paper(PaperRequest(count=2))
    w.finish()
    assert w.status(small) == "released" and w.score("Newbie") == 12
    full = w.net.request_paper(PaperRequest(count=10))
    w.finish()
    assert w.status(full) == "checking"  # still waiting for a trusted solver


def test_random_mistakes_never_leave_a_paper_stuck():
    rng = random.Random(1)

    def careless(text, right):
        return str(Fraction(right) + 1) if rng.random() < 0.15 else right

    for _ in range(25):
        w = World(["Aaa", "Bbb", "Ccc"], dict.fromkeys(("Aaa", "Bbb", "Ccc"), careless))
        paper = w.run()
        open_jobs = w.store.all("SELECT role FROM jobs WHERE status IN ('offered', 'working')")
        stuck = w.status(paper) not in ("released", "failed")
        if stuck:  # only acceptable while waiting for a new solver to join
            assert [j["role"] for j in open_jobs] == ["setter"]
            assert "solver" in w.net._open_roles(paper)


def test_reviews_need_a_finished_job_and_never_change_a_score():
    w = World()
    w.run()
    writer, good = w.ids["Writer"], w.ids["Good"]
    before = w.score("Good")
    w.say(writer, "REVIEW", "paper-1-solver-1", {"about": good, "stars": 5})
    assert w.count(Action.REVIEW_RECEIVED) == 1 and w.score("Good") == before
    for sender, about, job in [(writer, good, "paper-1-solver-1"), (good, good, "paper-1-solver-1"),
                               (w.ids["Desk"], good, "paper-1-solver-1"), (writer, good, "")]:
        with pytest.raises(NetworkError):
            w.say(sender, "REVIEW", job, {"about": about, "stars": 5})


def test_setter_with_several_wrong_answers_is_penalised_once():
    w = World()
    normal, first = w.questions, [True]

    def careless(count):
        out = normal(count)
        if first.pop() if first else False:
            for q in out[:3]:
                q["answer"] = "999"
        return out

    w.questions = careless
    assert w.status(w.run()) == "released"
    assert w.count(Action.WORK_WRONG, "Writer") == 1 and w.score("Writer") == 25


def test_after_a_penalty_an_agent_must_pass_a_small_job_before_a_full_one():
    w = World(["AAA", "Good"], {"AAA": wrong_three_times})
    for n in range(4):  # the better score, so it is the one hired
        w.store.log(Action.JOB_PASSED, agent_id=w.ids["AAA"], job_id=f"more-{n}", data={
            "kind": "full", "requester_id": "human", "requester_owner": "human",
            "requester_trusted": True})
    w.run()
    assert w.count(Action.WORK_WRONG, "AAA") == 1 and w.score("AAA") >= 25
    for n in range(3):  # points alone do not end it
        w.store.log(Action.REVIEW_RECEIVED, agent_id=w.ids["AAA"], job_id=str(n))
    assert reputation.on_probation(w.store, w.ids["AAA"])
    w.store.log(Action.JOB_PASSED, agent_id=w.ids["AAA"], job_id="small", data={
        "kind": "small", "requester_id": "human", "requester_owner": "human",
        "requester_trusted": True})
    assert not reputation.on_probation(w.store, w.ids["AAA"])


def test_every_second_small_paper_goes_to_a_newcomer_and_full_papers_never_do():
    w = World()
    w.join("New", "solver", score=10)
    hired = []
    for count in (3, 3, 10, 3, 3):
        paper = w.run(count=count)
        hired.append(next(e.agent_id for e in w.store.events(paper_id=paper)
                          if e.action == Action.HIRED and e.data["role"] == "solver"))
    good, new = w.ids["Good"], w.ids["New"]
    assert (hired[1], hired[2], hired[4]) == (new, good, new)


def test_two_new_accounts_cannot_release_a_paper_by_checking_each_other():
    w = World(solvers=(), automatic=True)
    registry.stop(w.store, w.ids["Writer"], "Away")
    w.join("NewWriter", "setter", score=10)
    w.join("NewSolver", "solver", score=10)
    w.join("NewFriend", "solver", score=10)
    paper = w.run(count=3)
    assert w.status(paper) == "verifying"
    w.join("Known", "solver")
    w.net.tick()
    w.finish()
    assert w.status(paper) == "released"


def test_a_hire_records_everyone_considered():
    w = World(solvers=("Good", "Other"))
    paper = w.run()
    [hire] = [e for e in w.store.events(paper_id=paper)
              if e.action == Action.HIRED and e.data["role"] == "solver"]
    assert {c["name"] for c in hire.data["candidates"]} == {"Good", "Other"}
    assert "ruled_out" in hire.data and hire.data["grounds"] == []


def test_calling_clear_questions_unclear_is_not_paid_work():
    w = World(solvers=("Shy",), wrong={"Shy": lambda text, right: (
        right if text not in w.answers else "unclear")})
    w.join("Good", "solver", score=35)
    before = w.score("Shy")
    paper = w.run()
    assert w.status(paper) == "released"
    assert w.score("Shy") == before and w.score("Good") > 35
