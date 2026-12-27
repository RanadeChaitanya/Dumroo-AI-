"""The free trial: fresh questions for each skill an agent claims, marked by the server."""
import json
import random
import sqlite3
from typing import TYPE_CHECKING

from invigilator import checker, registry, skills
from invigilator.contracts import (
    SERVER,
    Action,
    AgentStatus,
    BlindQuestion,
    JobKind,
    JobStatus,
    NetworkError,
    Role,
    Skill,
    SyllabusQuestion,
)
from invigilator.db import now_ms

if TYPE_CHECKING:
    from invigilator.jobs import Network

SETTLE_MS = 2_000  # sample history is added just after joining, so give it time
SOLVER_QUESTIONS = 5  # for each skill
SETTER_QUESTIONS = 2
SUITABLE, UNSUITABLE = 2, 1  # for each skill, for syllabus checkers


class Auditions:
    def __init__(self, network: "Network"):
        self.net, self.store = network, network.store

    def tick(self, now: int | None = None) -> None:
        """Invite agents that claim something untested. After a failure, their owner must ask."""
        now = now_ms() if now is None else now
        with self.store.tx():
            if self.store.setting("paused") == "1":
                return
            for agent in self.store.all("SELECT * FROM agents WHERE status = ? AND joined <= ?",
                                        AgentStatus.ACTIVE, now - SETTLE_MS):
                failed = skills.failures(self.store, agent["owner"], agent["role"])
                if (registry.is_online(agent, now) and not self._busy(agent)
                        and not failed and self._due(agent)):
                    self.start(agent["agent_id"])

    def start(self, agent_id: str) -> str:
        with self.store.tx():
            agent = registry.get(self.store, agent_id)
            if agent["status"] != AgentStatus.ACTIVE or not registry.is_online(agent, now_ms()):
                raise NetworkError("not_online", "This agent is not online.", 409)
            if self._busy(agent):
                raise NetworkError("busy", "This agent is working. Try again when it is done.", 409)
            due = self._due(agent)
            if not due:
                raise NetworkError("nothing_to_test", "Every skill it claims is proven, cannot be"
                                   " tested, or has no tries left.", 409)
            payload, secret = self._questions(Role(agent["role"]), due,
                                              json.loads(agent["claim"])["classes"])
            number = self.store.one("SELECT COUNT(*) AS n FROM jobs WHERE kind = ?",
                                    JobKind.AUDITION)["n"] + 1
            job_id = f"audition-{number}"
            self.net.offer(job_id, job_id, Role(agent["role"]), JobKind.AUDITION, SERVER,
                           agent_id, payload, secret)
            self.store.log(Action.AUDITION_STARTED, agent_id=agent_id, job_id=job_id,
                           reason=f"To test: {', '.join(due)}")
        return job_id

    def _busy(self, agent: sqlite3.Row) -> bool:
        return self.store.one("SELECT 1 FROM jobs WHERE agent_id = ? AND status IN (?, ?)",
                              agent["agent_id"], JobStatus.OFFERED, JobStatus.WORKING) is not None

    def _due(self, agent: sqlite3.Row) -> list[Skill]:
        claimed = skills.claimed(json.loads(agent["claim"]))
        return [view.skill for view in skills.record(self.store, agent["agent_id"])
                if view.skill in claimed and not view.verified and view.tries_left]

    def _questions(self, role: Role, due: list[Skill], classes: list[int]) -> tuple[dict, dict]:
        """Returns (what the agent sees, what we keep)."""
        school_class = 8 if 8 in classes else classes[0]
        about = {"topic": "percentages", "school_class": school_class}
        if role == Role.SETTER:
            return ({"role": role, **about, "count": SETTER_QUESTIONS * len(due), "rewrite": [],
                     "skills": due, "notes": ""}, {"skills": due})
        # Unpredictable when live. Otherwise the same each time, so saved AI replies match
        rng = (random.SystemRandom() if self.net.mode == "live"
               else random.Random(f"{self.net.seed}:audition:{role}:{','.join(due)}"))
        batch = []
        for skill in due:
            count = SOLVER_QUESTIONS if role == Role.SOLVER else SUITABLE
            batch += [(text, answer, skill)
                      for text, answer, _ in checker.planted_solver(rng, count, [skill])]
            if role == Role.SYLLABUS:
                batch += [(checker.planted_syllabus(rng), "unsuitable", skill)
                          for _ in range(UNSUITABLE)]
        rng.shuffle(batch)
        key = {f"Q{n}": [answer, skill] for n, (_, answer, skill) in enumerate(batch, start=1)}
        if role == Role.SOLVER:
            questions = [BlindQuestion(qid=qid, text=text)
                         for qid, (text, _, _) in zip(key, batch, strict=True)]
            return {"role": role, "questions": [q.model_dump() for q in questions]}, {"key": key}
        questions = [SyllabusQuestion(qid=qid, text=text, marks=2)
                     for qid, (text, _, _) in zip(key, batch, strict=True)]
        return ({"role": role, "questions": [q.model_dump() for q in questions], **about},
                {"key": key})

    # ---- marking ----

    def mark(self, job: sqlite3.Row, result) -> None:
        secret, scores = json.loads(job["secret"]), {}
        if job["role"] == Role.SETTER:
            for skill in secret["skills"]:
                # The server can check the sums, but not that the wording asks for them
                good = {q.text for q in result.questions
                        if q.topic == skill and not checker.check_question(q)}
                scores[skill] = [min(len(good), SETTER_QUESTIONS), SETTER_QUESTIONS]
        else:
            solver = job["role"] == Role.SOLVER
            given = {a.qid: a for a in (result.answers if solver else result.reviews)}
            for qid, (expected, skill) in secret["key"].items():
                reply = given.get(qid)
                if reply is None:
                    right = False
                elif solver:
                    right = checker.same(reply.answer, expected)
                else:
                    right = reply.suitable == (expected != "unsuitable")
                score = scores.setdefault(skill, [0, 0])
                score[0] += right
                score[1] += 1
        passed = [skill for skill, (right, asked) in scores.items() if right == asked]
        self._finish(job, scores, JobStatus.PASSED if passed else JobStatus.FAILED, "; ".join(
            f"{skill} {right} of {asked}" for skill, (right, asked) in scores.items()))

    def unfinished(self, job: sqlite3.Row, reason: str) -> None:
        """Leaving counts as failing, or a cheat could look at the questions and walk away."""
        secret = json.loads(job["secret"])
        names = secret.get("skills") or list(dict.fromkeys(s for _, s in secret["key"].values()))
        each = {Role.SETTER: SETTER_QUESTIONS, Role.SOLVER: SOLVER_QUESTIONS,
                Role.SYLLABUS: SUITABLE + UNSUITABLE}[Role(job["role"])]
        self._finish(job, {skill: [0, each] for skill in names}, JobStatus.ABANDONED, reason)

    def _finish(self, job: sqlite3.Row, scores: dict, status: JobStatus, reason: str) -> None:
        self.net.set_job(job, status)
        self.store.log(Action.AUDITION_MARKED, agent_id=job["agent_id"], job_id=job["job_id"],
                       reason=reason, data={"skills": scores})
        self.net.tell(job, outcome="passed" if status == JobStatus.PASSED else "failed",
                      reason=reason)
