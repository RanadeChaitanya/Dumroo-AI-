"""Skills are proven in auditions, not claimed on a card."""
import json

import pytest

from invigilator import llm, postoffice, registry, skills
from invigilator.auditions import SETTLE_MS
from invigilator.contracts import (
    Action,
    AiCall,
    NetworkError,
    PaperRequest,
    Skill,
)
from invigilator.db import now_ms
from invigilator.jobs import WORK_MS
from tests.test_app import OPERATOR, serve
from tests.test_jobs import World, always_wrong

ONE = [Skill.PERCENTAGES]


@pytest.fixture
def world():
    world = World()
    for name, role in (("New", "solver"), ("NewDesk", "syllabus"), ("NewWriter", "setter")):
        world.join(name, role, score=10, proven=False)
    return world


def take(world, name, mistakes=0):
    """Start an audition and answer it, getting this many questions wrong."""
    agent = world.ids[name]
    job_id = world.net.auditions.start(agent)
    [offer] = [m for m in postoffice.collect(world.store, agent) if m["type"] == "JOB_OFFER"]
    world.say(agent, "ACCEPT", job_id)
    body, secret = offer["body"], json.loads(world.net.job(job_id)["secret"])
    if body["role"] == "setter":
        questions = [{"text": f"What is 10% of {n + 1}00 rupees?", "answer": str((n + 1) * 10),
                      "formula": f"{n + 1}00 * 10 / 100", "marks": 1,
                      "topic": body["skills"][n % len(body["skills"])]}
                     for n in range(body["count"])]
        for question in questions[:mistakes]:
            question["answer"] = "999"
        result = {"questions": questions}
    else:
        key = {qid: expected for qid, (expected, _) in secret["key"].items()}
        wrong = list(key)[:mistakes]
        if body["role"] == "solver":
            result = {"answers": [{"qid": q, "answer": "9999999" if q in wrong else a}
                                  for q, a in key.items()]}
        else:
            result = {"reviews": [{"qid": q, "reason": "ok",
                                   "suitable": (a != "unsuitable") != (q in wrong)}
                                  for q, a in key.items()]}
    world.say(agent, "RESULT", job_id, {"result": result})
    return body


@pytest.mark.parametrize("name", ["New", "NewDesk", "NewWriter"])
def test_every_role_proves_a_skill_by_getting_all_of_it_right(world, name):
    agent = world.ids[name]
    assert skills.verified(world.store, agent) == set()
    body = take(world, name, mistakes=1)
    assert "key" not in json.dumps(body) and "unsuitable" not in json.dumps(body)
    assert skills.verified(world.store, agent) == set()
    take(world, name)
    assert skills.verified(world.store, agent) == set(ONE)
    with pytest.raises(NetworkError, match="proven"):
        world.net.auditions.start(agent)


def test_tries_are_counted_for_the_owner_not_the_agent(world):
    for _ in range(3):
        take(world, "New", mistakes=1)
    with pytest.raises(NetworkError, match="no tries left"):
        world.net.auditions.start(world.ids["New"])
    again = world.join("New again", "solver", owner="New Ltd", score=10, proven=False)
    assert skills.record(world.store, again)[0].tries_left == 0


def test_walking_away_counts_as_failing_but_costs_no_points(world):
    agent = world.ids["New"]
    job_id = world.net.auditions.start(agent)
    world.say(agent, "ACCEPT", job_id)
    world.net.tick(now_ms() + WORK_MS + 60_000)
    assert world.store.one("SELECT status FROM jobs WHERE job_id = ?", job_id)[0] == "abandoned"
    assert skills.record(world.store, agent)[0].tries_left == 2
    assert world.count(Action.JOB_ABANDONED) == 0


def test_the_network_invites_newcomers_but_never_repeats_a_failed_audition(world):
    world.net.auditions.tick()
    assert world.count(Action.AUDITION_STARTED) == 0  # just joined
    later = now_ms() + SETTLE_MS
    world.net.auditions.tick(later)
    assert world.count(Action.AUDITION_STARTED) == 3  # the three with nothing proven
    world.net.auditions.tick(later)
    assert world.count(Action.AUDITION_STARTED) == 3
    world.net.tick(now_ms() + 60_000)  # nobody answered
    world.net.auditions.tick(later)
    assert world.count(Action.AUDITION_STARTED) == 3


def test_an_owner_whose_first_agent_passed_gets_the_second_one_tested_too():
    world = World([])
    world.join("First", "solver", owner="Tara Tutors")
    world.join("Second", "solver", owner="Tara Tutors", proven=False)
    world.net.auditions.tick(now_ms() + SETTLE_MS)
    assert [e["agent_id"] for e in world.store.all(
        "SELECT agent_id FROM events WHERE action = ?", Action.AUDITION_STARTED)
    ] == [world.ids["Second"]]


def test_an_unproven_solver_is_not_hired_and_a_proven_one_is():
    world = World(["Good"])
    world.store.log(Action.WORK_WRONG, agent_id=world.ids["Good"], job_id="old")
    assert skills.verified(world.store, world.ids["Good"]) == set()  # a penalty ends its proof
    paper = world.run(count=2)
    assert world.status(paper) == "checking" and not world.seen
    take(world, "Good")
    assert skills.verified(world.store, world.ids["Good"]) == set(ONE)


def test_good_in_the_trial_then_bad_on_the_job_is_caught():
    world = World(["Star"], {"Star": always_wrong})
    world.run()
    assert skills.verified(world.store, world.ids["Star"]) == set()


def test_a_brief_reaches_the_setter_and_its_labels_are_enforced():
    world = World()
    request = PaperRequest(count=2, skills=["simple interest"], notes="about a bank",
                           prompt="two interest sums please")
    world.net.request_paper(request)
    [offer] = postoffice.collect(world.store, world.ids["Writer"])
    assert offer["body"]["skills"] == ["simple interest"]
    assert offer["body"]["notes"] == "about a bank" and "please" not in json.dumps(offer)
    world.react("Writer", world.ids["Writer"], offer)  # labels them "percentages"
    notes = [q["note"] for q in world.net.questions("paper-1")]
    assert notes == ["It is not labelled with a skill from the brief"] * 2
    assert world.count(Action.WORK_WRONG) == 0


def test_planted_questions_come_from_the_papers_own_skills():
    world = World()
    world.net.request_paper(PaperRequest(count=6, skills=["simple interest"]))
    paper = world.net.paper("paper-1")
    _, secret = world.net.mix(paper, "solver", [])
    assert set(secret["skills"].values()) == {"simple interest"} and len(secret["planted"]) == 2


@pytest.mark.parametrize(("right", "asked", "sure"), [(5, 5, 61), (0, 5, 1), (20, 20, 87),
                                                     (4, 5, 42)])
def test_a_little_evidence_proves_only_a_little(right, asked, sure):
    assert skills.sure(right, asked) == sure


def test_a_prompt_becomes_a_brief_and_sets_no_paper(monkeypatch):
    from invigilator.db import Store

    server = serve(Store())
    seen = {}

    def ask(system, user, schema, **_):
        seen["user"] = user
        return schema(skills=["simple interest", "percentages"], school_class=7, count=5,
                      notes="cricket", left_out="No diagrams."), AiCall(
                          model="m", mode="replay", prompt_version="v")

    monkeypatch.setattr(llm, "ask", ask)
    reply = server.post("/api/brief", json={"prompt": " five sums on interest "}, headers=OPERATOR)
    assert reply.json() == {"skills": ["percentages", "simple interest"], "school_class": 7,
                            "count": 5, "notes": "cricket", "left_out": "No diagrams."}
    assert seen["user"] == "five sums on interest"
    assert server.get("/api/state", headers=OPERATOR).json()["papers"] == []


def test_a_brief_that_fails_says_what_to_do():
    from invigilator.db import Store

    reply = serve(Store()).post("/api/brief", json={"prompt": "never recorded"}, headers=OPERATOR)
    assert reply.status_code == 502 and "fill it in yourself" in reply.json()["message"]


def test_failing_paid_work_uses_up_a_try_and_waits_for_the_owner():
    w = World(solvers=())
    w.join("Relapse", "solver")
    relapse, owner = w.ids["Relapse"], "Relapse Ltd"
    w.store.log(Action.PLANTED_FAILED, agent_id=relapse, job_id="j", data={"slip": False})
    w.store.log(Action.WORK_WRONG, agent_id=relapse, job_id="j", data={"slip": False})
    assert set(skills.failures(w.store, owner, "solver").values()) == {1}  # one job, one try
    w.net.auditions.tick(now_ms() + 60_000)
    assert not w.net.auditions._busy(registry.get(w.store, relapse))
    w.net.auditions.start(relapse)  # its owner may still ask
    assert w.net.auditions._busy(registry.get(w.store, relapse))
