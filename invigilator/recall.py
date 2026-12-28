"""Finds bad work after release, takes it back and has only the bad parts redone.

The idea comes from food safety: trace a bad batch, recall what it touched, keep the rest.
"""
from __future__ import annotations

import json
import sqlite3
from collections import Counter
from typing import TYPE_CHECKING

from invigilator import checker, matcher, registry, skills
from invigilator.contracts import (
    HUMAN,
    Action,
    JobKind,
    JobStatus,
    NetworkError,
    PaperStatus,
    QuestionStatus,
    Role,
    SolverResult,
)

if TYPE_CHECKING:
    from invigilator.jobs import Network

SPOT, CONFIRM = "spot", "confirm"
REPAIRING = (PaperStatus.VERIFYING, PaperStatus.RECALLED)
MAX_SETTERS = 4  # setters tried on one paper before giving up
SUSPEND_AFTER = 2  # proven wrong questions in one paper; one could be a slip


def _model(agent: sqlite3.Row) -> str:
    return json.loads(agent["claim"])["model"]


class Recall:
    automatic = True  # tests about other rules turn this off

    def __init__(self, network: Network):
        self.net, self.store = network, network.store

    # ---- checking finished work ----

    def unchecked(self, paper_id: str) -> list[str]:
        """Approved questions that no outsider has solved yet."""
        done = {question_id for job in self.net.jobs(paper_id, Role.SOLVER)
                for question_id in json.loads(job["secret"]).get("given", {})
                if "purpose" in json.loads(job["secret"])}
        return [q["question_id"] for q in self.net.questions(paper_id)
                if q["status"] == QuestionStatus.APPROVED and q["question_id"] not in done]

    def check_first(self, paper_id: str) -> bool:
        """Before release, have an outsider solve it again. The setter cannot choose who.

        Returns False if there is nothing to check or nobody free to do it.
        """
        waiting = self.unchecked(paper_id) if self.automatic else []
        paper = self.net.paper(paper_id)
        parts: dict[str, list[str]] = {}
        for question_id in waiting:
            parts.setdefault(self.net.question(question_id)["solver_job"], []).append(question_id)
        # If nobody is free of the whole paper, whoever solved one part can check another. The rest
        # comes round again after each check
        if not waiting or not any(self._hire(paper, SPOT, some)
                                  for some in (waiting, *parts.values())):
            return False
        if paper["status"] not in REPAIRING:
            self.store.run("UPDATE papers SET status = ? WHERE paper_id = ?",
                           PaperStatus.VERIFYING, paper_id)
        return True

    def spot_check(self, paper_id: str) -> str:
        """Have a released paper solved again by someone who never worked on it."""
        with self.store.tx():
            paper = self.net.paper(paper_id)
            if paper is None:
                raise NetworkError("unknown_paper", "There is no paper with this ID.", 404)
            if self.store.setting("paused") == "1":
                raise NetworkError("network_stopped", "Resume the network first.", 423)
            if paper["status"] != PaperStatus.RELEASED or self._active(paper_id):
                raise NetworkError("not_now", "Only a released paper that is not already being"
                                   " checked can be spot-checked.", 409)
            questions = self.net.questions(paper_id)
            job_id = self._hire(paper, SPOT, [q["question_id"] for q in questions])
            if job_id is None:
                raise NetworkError("no_checker", "No independent solver is free. It must be online,"
                                   " trusted, and from an owner with no part in this paper.", 409)
            return job_id

    def _hire(self, paper: sqlite3.Row, purpose: str, question_ids: list[str],
              after: str = "") -> str | None:
        """Hire a solver whose owner had no part in these questions."""
        paper_id = paper["paper_id"]
        made_by = {question[side] for question in map(self.net.question, question_ids)
                   for side in ("setter_job", "solver_job")}
        involved = {self._agent(job)["owner"] for job in self.net.jobs(paper_id, None)
                    if job["job_id"] in made_by | {after} or (
                        "purpose" in json.loads(job["secret"])
                        and job["status"] != JobStatus.PASSED)}
        involved = {name for owner in involved for name in registry.circle(self.store, owner)}
        # Trusted agents only, even for a small paper, or one person's two new accounts could
        # check each other's work
        free, ruled_out = matcher.consider(
            self.store, Role.SOLVER, skills.needed(paper), paper["school_class"], JobKind.FULL,
            HUMAN)
        ruled_out += [{"agent_id": row["agent_id"], "name": row["name"],
                       "why": "Its owner had a part in these questions"}
                      for row in free if row["owner"] in involved]
        free = [row for row in free if row["owner"] not in involved]
        if not free:
            return None
        # Two copies of one AI model tend to make the same mistake. Models are only claimed, so
        # this can help but proves nothing
        used = {_model(self._agent(self.net.job(q["solver_job"])))
                for q in map(self.net.question, question_ids) if q["solver_job"]}
        other_model = [row for row in free if _model(row) not in used]
        best = self.net.best(other_model or free, skills.needed(paper))
        real = [(q["text"], q["marks"], q["question_id"], None)
                for q in map(self.net.question, question_ids)]
        payload, secret = self.net.mix(paper, Role.SOLVER, real)
        secret |= {"purpose": purpose, "after": after, "settled": True}
        job_id = self.net.new_job(paper, Role.SOLVER, HUMAN, best["agent_id"], payload, secret)
        compared = self.net.explain(paper, free, ruled_out, best)
        same_model = [row["agent_id"] for row in free if other_model and row not in other_model]
        rivals = [c for c in compared["candidates"] if c["agent_id"] not in same_model]
        self.store.log(Action.HIRED, agent_id=best["agent_id"], paper_id=paper_id, job_id=job_id,
                       reason="Its owner had no part in these questions"
                       + (", and it claims a different AI model from the solver"
                          if other_model else "")
                       + f". {matcher.why_best(rivals, best['agent_id'])}",
                       data={"by": HUMAN, "role": Role.SOLVER, "purpose": purpose,
                             "other_model": bool(other_model), "same_model": same_model,
                             **compared})
        return job_id

    def refill(self, job: sqlite3.Row) -> None:
        """A checker left or failed. Hire another, or drop what nobody can settle."""
        secret = json.loads(job["secret"])
        waiting = [i for i in secret["real"].values()
                   if self.net.question(i)["status"] != QuestionStatus.REPLACED]
        again = self._hire(self.net.paper(job["paper_id"]), secret["purpose"], waiting,
                           secret["after"])
        if again is None and secret["purpose"] == SPOT:
            self.store.log(Action.SPOT_CHECK, paper_id=job["paper_id"], job_id=job["job_id"],
                           reason="Not finished: no other independent solver is free")
        elif again is None:
            self._decide(job["paper_id"], self.net.job(secret["after"]), proven=[], unclear=waiting)

    def check(self, job: sqlite3.Row, result: SolverResult) -> None:
        """Compare a checker's answers with the released key."""
        secret, answers = json.loads(job["secret"]), {a.qid: a.answer for a in result.answers}
        given = {question_id: checker.tidy(answers[qid])
                 for qid, question_id in secret["real"].items()}
        self.net.set_secret(job["job_id"], secret | {"given": given})
        self.net.set_job(job, JobStatus.PASSED)
        agrees = {i: checker.same(answer, self.net.question(i)["answer"])
                  for i, answer in given.items()}
        if secret["purpose"] == SPOT:
            self._first_opinion(job, agrees)
        else:
            self._second_opinion(job, self.net.job(secret["after"]), given, agrees)

    def _first_opinion(self, job: sqlite3.Row, agrees: dict[str, bool]) -> None:
        paper_id, wrong = job["paper_id"], [i for i, same in agrees.items() if not same]
        self.store.log(Action.SPOT_CHECK, agent_id=job["agent_id"], paper_id=paper_id,
                       job_id=job["job_id"], data={"disagrees": len(wrong), "of": len(agrees)},
                       reason=f"Disagrees with the key on {len(wrong)} of {len(agrees)} questions")
        if self.net.paper(paper_id)["status"] in REPAIRING:
            self._reinstate([i for i, same in agrees.items() if same], job)
        if not wrong:
            self.net.pay(job)
            self._continue(paper_id)
            return
        for question_id in wrong:
            self._hold(question_id, "A spot check got a different answer")
        if self._hire(self.net.paper(paper_id), CONFIRM, wrong, after=job["job_id"]) is None:
            self._decide(paper_id, self.net.job(job["job_id"]), proven=[], unclear=wrong)

    def _second_opinion(self, job: sqlite3.Row, first: sqlite3.Row, given: dict[str, str],
                        agrees: dict[str, bool]) -> None:
        earlier = json.loads(first["secret"])["given"]
        proven, unclear, first_wrong = [], [], 0
        for question_id, answer in given.items():
            if agrees[question_id]:
                first_wrong += checker.parses(earlier[question_id])
                self._reinstate([question_id], job)
            elif checker.same(answer, earlier[question_id]):
                proven.append(question_id)
            else:
                unclear.append(question_id)
        self.store.log(Action.SPOT_CHECK, agent_id=job["agent_id"], paper_id=job["paper_id"],
                       job_id=job["job_id"], data={"proven_wrong": len(proven), "of": len(given)},
                       reason=f"A second solver proved {len(proven)} of {len(given)} keys wrong")
        self.net.pay(job)
        if first_wrong:
            self.net.mark_wrong(first, "A second solver agreed with the key instead", first_wrong)
        self._decide(job["paper_id"], self.net.job(first["job_id"]), proven, unclear)

    def _decide(self, paper_id: str, first: sqlite3.Row, proven: list[str],
                unclear: list[str]) -> None:
        """Both opinions are in. Recall the paper if any question has to go."""
        self.net.pay(first)  # does nothing but say so if its own work was wrong
        if not proven and not unclear:
            self._continue(paper_id)
            return
        self._recall_paper(paper_id, f"{len(proven)} wrong answer keys were proven after release"
                           if proven else "Some wording may be unclear. Nobody is blamed")
        blamed = Counter(question[side] for question in map(self.net.question, proven)
                         for side in ("setter_job", "solver_job"))
        culprits = Counter()
        for job_id, count in blamed.items():
            culprits[self.net.job(job_id)["agent_id"]] += count
        for job in map(self.net.job, blamed):
            self.net.mark_wrong(job, "Two independent solvers proved its answer wrong",
                                blamed[job["job_id"]],
                                serious=culprits[job["agent_id"]] >= SUSPEND_AFTER)
        for question_id, problem in [
                *((i, "Two independent solvers agree the key is wrong") for i in proven),
                *((i, "Solvers disagree, so the wording may be unclear") for i in unclear)]:
            self.net.reject(self.net.question(question_id), problem)
        for agent_id, count in culprits.items():
            serious = count >= SUSPEND_AFTER
            self._take_back(agent_id, None if serious else paper_id)
            if serious:
                registry.suspend(self.store, agent_id,
                                 f"Behind {count} wrong answers in a finished paper")
        # What the first checker already confirmed does not need checking again
        given = json.loads(first["secret"])["given"]
        self._reinstate([i for i, answer in given.items()
                         if checker.same(answer, self.net.question(i)["answer"])], first)
        self._continue(paper_id)

    # ---- taking work back ----

    def _take_back(self, agent_id: str, only_paper: str | None) -> None:
        """Hold everything that relied on this agent and reverse the points it earned."""
        for job in self.store.all("SELECT * FROM jobs WHERE agent_id = ? AND role IN (?, ?)",
                                  agent_id, Role.SETTER, Role.SOLVER):
            if only_paper and job["paper_id"] != only_paper:
                continue
            earned, recalled = (self.store.one(
                "SELECT 1 FROM events WHERE action = ? AND job_id = ?", action, job["job_id"])
                for action in (Action.JOB_PASSED, Action.WORK_RECALLED))
            if earned and not recalled:
                self.store.log(Action.WORK_RECALLED, agent_id=agent_id, job_id=job["job_id"],
                               paper_id=job["paper_id"], data={"recalled_job_id": job["job_id"]},
                               reason="Loses the points this work earned")
            touched = [q for q in self.net.questions(job["paper_id"])
                       if self._relies_on(q, job["job_id"])
                       and q["status"] in (QuestionStatus.APPROVED, QuestionStatus.PENDING)]
            if not touched:
                continue
            if self.net.paper(job["paper_id"])["status"] in (PaperStatus.RELEASED, *REPAIRING):
                self._recall_paper(job["paper_id"], "It relied on an agent caught cheating")
                for question in touched:
                    self._hold(question["question_id"], "It relied on an agent caught cheating")
            else:  # not released yet, so nothing to recall: write these again
                for question in touched:
                    self.net.reject(question, "It relied on an agent caught cheating")

    def _relies_on(self, question: sqlite3.Row, job_id: str) -> bool:
        """A question an outsider has confirmed stands on that check, not on its setter."""
        if question["solver_job"] == job_id:
            return True
        solver_job = self.net.job(question["solver_job"])
        confirmed = solver_job is not None and "purpose" in json.loads(solver_job["secret"])
        return question["setter_job"] == job_id and not confirmed

    def _recall_paper(self, paper_id: str, reason: str) -> None:
        if self.net.paper(paper_id)["status"] == PaperStatus.RELEASED:
            self.store.run("UPDATE papers SET status = ?, rounds = 0 WHERE paper_id = ?",
                           PaperStatus.RECALLED, paper_id)
            self.store.log(Action.PAPER_RECALLED, paper_id=paper_id, reason=reason)

    def _hold(self, question_id: str, reason: str) -> None:
        question = self.net.question(question_id)
        if question["status"] != QuestionStatus.HELD:
            self.net.set_question(question, status=QuestionStatus.HELD, note=reason)
            self.store.log(Action.QUESTION_HELD, paper_id=question["paper_id"],
                           question_id=question_id, reason=reason)

    def _reinstate(self, question_ids: list[str], job: sqlite3.Row) -> None:
        """An independent solver confirmed these, so they stand on its work from now on."""
        given = json.loads(self.net.job(job["job_id"])["secret"])["given"]
        for question in map(self.net.question, question_ids):
            if question["status"] == QuestionStatus.HELD:
                self.net.set_question(question, status=QuestionStatus.APPROVED, note="",
                                      solver_job=job["job_id"],
                                      solver_answer=given[question["question_id"]])
                self.store.log(Action.QUESTION_REINSTATED, paper_id=question["paper_id"],
                               question_id=question["question_id"], agent_id=job["agent_id"],
                               job_id=job["job_id"], reason="An independent solver confirmed it")

    # ---- putting the paper right ----

    def tick(self) -> None:
        """Pick up papers that are waiting for someone to become free."""
        for paper in self.store.all("SELECT * FROM papers WHERE status IN (?, ?)", *REPAIRING):
            self._continue(paper["paper_id"])
        if not self.automatic:
            return
        for paper in self.store.all("SELECT * FROM papers WHERE status = ?", PaperStatus.RELEASED):
            waiting = self.unchecked(paper["paper_id"])
            if waiting and not self._active(paper["paper_id"]):
                self._hire(paper, SPOT, waiting)

    def _continue(self, paper_id: str) -> None:
        """Next step for a paper in repair: check what is held, rewrite what is bad, release."""
        paper = self.net.paper(paper_id)
        if paper["status"] not in REPAIRING or self._active(paper_id):
            return
        by_status = {status: [q["question_id"] for q in self.net.questions(paper_id)
                              if q["status"] == status] for status in QuestionStatus}
        if by_status[QuestionStatus.HELD]:
            self._hire(paper, SPOT, by_status[QuestionStatus.HELD])
        elif by_status[QuestionStatus.REJECTED]:
            if len(self.net.jobs(paper_id, Role.SETTER)) >= MAX_SETTERS:
                self.net.fail_paper(paper_id, "Still not right after several setters tried")
            else:
                self.net.hire_setter(paper_id)
        else:
            self.net.release(paper_id, "Every question passed every check")

    def _active(self, paper_id: str) -> bool:
        return bool(self.net.jobs(paper_id, None, JobStatus.OFFERED, JobStatus.WORKING))

    def _agent(self, job: sqlite3.Row) -> sqlite3.Row:
        return registry.get(self.store, job["agent_id"])
