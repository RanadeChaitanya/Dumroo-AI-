"""A setter may split the solving of a paper among specialists."""
import json

from agents.setter import Setter
from invigilator.contracts import Action, NetworkError, PaperRequest, Skill
from tests.test_jobs import World

BOTH = [Skill.PROFIT, Skill.INTEREST]


class Split(World):
    """One solver has proven only simple interest and has no record yet."""

    def __init__(self, **kwargs):
        super().__init__(solvers=("Good", "Other"), **kwargs)
        self.join("Niche", "solver", score=10, proven=False)
        self.store.log(Action.AUDITION_MARKED, agent_id=self.ids["Niche"],
                       data={"skills": {Skill.INTEREST: [5, 5]}})
        self.wanted = {Skill.INTEREST: "Niche", Skill.PROFIT: "Good"}
        self.later = []  # parts to ask about again once somebody is free

    def questions(self, count):
        made = super().questions(count)
        for n, question in enumerate(made):
            question["topic"] = BOTH[n % 2]
        return made

    def react(self, name, agent_id, m):
        body, job = m["body"], m["job_id"]
        if body.get("next") == "find_partners" and "by_skill" in body:
            for role in body["roles"]:
                for part in Setter.split(None, body) if role == "solver" else [()]:
                    self.say(agent_id, "FIND_PARTNER", job, {
                        "role": role, "skill": "x", "school_class": 8, "part": list(part)})
        elif m["type"] == "SHORTLIST" and body.get("part"):
            names = {c["name"]: c["agent_id"] for c in body["candidates"]}
            if not names:
                self.later.append((agent_id, job, body["part"]))
                return
            pick = names.get(self.wanted[body["part"][0]]) or next(iter(names.values()))
            try:
                self.say(agent_id, "JOB_OFFER", job, {
                    "request_id": body["request_id"], "agent_id": pick, "reason": "x"}, to=pick)
            except NetworkError:  # it has taken the other part meanwhile
                self.later.append((agent_id, job, body["part"]))
        else:
            super().react(name, agent_id, m)

    def finish(self):
        super().finish()
        while self.later:
            agent_id, job, part = self.later.pop()
            self.say(agent_id, "FIND_PARTNER", job, {
                "role": "solver", "skill": "x", "school_class": 8, "part": part})
            super().finish()

    def run(self, count=6):
        paper = self.net.request_paper(PaperRequest(count=count, skills=BOTH))
        self.finish()
        return paper

    def solving(self, paper):
        return {(self.name(j["agent_id"]), *json.loads(j["secret"])["part"]): j
                for j in self.net.jobs(paper, "solver") if "purpose" not in json.loads(j["secret"])}

    def name(self, agent_id):
        return next(n for n, i in self.ids.items() if i == agent_id)


def test_each_part_goes_to_a_specialist_and_nobody_sees_the_rest():
    w = Split()
    paper = w.run()
    jobs = w.solving(paper)
    assert set(jobs) == {("Niche", Skill.INTEREST), ("Good", Skill.PROFIT)}
    assert w.status(paper) == "released"
    for (_, skill), job in jobs.items():
        secret = json.loads(job["secret"])
        assert len(secret["real"]) == 3 and set(secret["skills"].values()) == {skill}
        assert {w.net.question(i)["topic"] for i in secret["real"].values()} == {skill}
        assert job["kind"] == "small"


def test_nobody_gets_two_parts_while_somebody_else_can():
    w = Split()
    w.wanted = {Skill.INTEREST: "Good", Skill.PROFIT: "Good"}
    paper = w.run()
    assert len({name for name, _ in w.solving(paper)}) == 2
    alone = Split()
    for name in ("Niche", "Other"):
        alone.store.run("UPDATE agents SET last_seen = 0 WHERE agent_id = ?", alone.ids[name])
    paper = alone.run()
    assert {name for name, _ in alone.solving(paper)} == {"Good"}
    assert alone.status(paper) == "released"


def test_one_bad_part_is_given_to_someone_else_and_the_rest_is_kept():
    w = Split(wrong={"Niche": lambda text, right: "7"})
    paper = w.run()
    jobs = w.solving(paper)
    assert w.status(paper) == "released"
    assert jobs["Niche", Skill.INTEREST]["status"] == "failed"
    assert jobs["Good", Skill.PROFIT]["status"] == "passed"
    assert len(w.net.jobs(paper, "solver")) == 3  # the good part was not solved again


def test_a_dispute_in_one_part_waits_for_the_others(monkeypatch):
    slip = iter([True])
    w = Split(wrong={"Good": lambda text, right: "7" if "question" in text and next(slip, False)
                     else right})
    paper = w.run()
    assert w.status(paper) == "released"


def test_two_solvers_check_each_others_parts_before_release():
    w = Split(automatic=True)
    w.wanted = {Skill.INTEREST: "Other", Skill.PROFIT: "Good"}
    paper = w.run()
    assert w.status(paper) == "released"
    checks = [j for j in w.net.jobs(paper, "solver") if "purpose" in json.loads(j["secret"])]
    assert {w.name(j["agent_id"]) for j in checks} == {"Good", "Other"}
    assert w.net.recall.unchecked(paper) == []
    for check in checks:
        for question_id in json.loads(check["secret"])["given"]:
            solver = w.net.job(w.net.question(question_id)["solver_job"])
            assert solver["agent_id"] != check["agent_id"]


def test_a_new_specialists_part_must_be_solved_again_before_release():
    w = Split(automatic=True)
    w.net.recall._hire = lambda *args, **kwargs: None  # no outsider is free
    assert w.status(w.run()) == "verifying"


def test_the_setter_decides_when_splitting_is_worth_it():
    def split(**by_skill):
        return Setter.split(None, {"by_skill": by_skill})

    assert Setter.split(None, {}) == split(a=9) == split(a=1, b=2) == [()]
    assert split(a=2, b=3) == [("b",), ("a",)]
    assert split(a=4, b=3, c=2, d=1) == [("a",), ("b",), ("c", "d")]
