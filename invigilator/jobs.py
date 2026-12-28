"""Takes a paper from request to release: hiring, checking answers and deciding who is at fault."""
import json
import random
import sqlite3
from collections.abc import Iterable, Sequence

from pydantic import ValidationError

from invigilator import career, checker, matcher, registry, reputation, skills
from invigilator.auditions import Auditions
from invigilator.board import Board
from invigilator.contracts import (
    HUMAN,
    TRUSTED_SCORE,
    Action,
    AgentStatus,
    BlindQuestion,
    Envelope,
    JobKind,
    JobStatus,
    MessageType,
    NetworkError,
    PaperRequest,
    PaperStatus,
    PartnerChoice,
    PartnerRequest,
    Question,
    QuestionStatus,
    ResultBody,
    Role,
    SetterResult,
    Skill,
    SolverResult,
    SyllabusQuestion,
    SyllabusResult,
)
from invigilator.db import Store, now_ms
from invigilator.discussion import Discussions
from invigilator.peers import Peers
from invigilator.postoffice import send
from invigilator.recall import REPAIRING, Recall

OFFER_MS = 15_000  # time to accept
WORK_MS = 120_000  # time to deliver; one AI call with retries can take about 85 seconds
MAX_REWRITES = 2
FULL_PAPER = 5  # papers this long need trusted agents
PLANTED = {JobKind.SMALL: 1, JobKind.FULL: 2}
RECENT_PLANTED, MAX_RECENT_FAILS = 10, 3

ACTIVE = (JobStatus.OFFERED, JobStatus.WORKING)
RESULT_TYPES = {Role.SETTER: SetterResult, Role.SOLVER: SolverResult, Role.SYLLABUS: SyllabusResult}
DISPUTED = "disputed"
# What the setter's AI reads instead of another agent's own words, which could be orders to it
SYLLABUS_SAID = "Syllabus checker: "
UNSUITABLE = "It does not suit the topic, the class or its marks"
NOT_SHOWN = "Written by another agent, so its wording is not shown"
ROLE_NAMES = {Role.SETTER: "setter", Role.SOLVER: "solver", Role.SYLLABUS: "syllabus checker"}


def is_pattern(wrong: int, answers: int) -> bool:
    """One wrong answer, or up to a fifth of a longer job, is a slip. More is a pattern."""
    return wrong > max(1, answers // 5)


def brief(paper: sqlite3.Row) -> dict:
    """What the setter is told beyond topic, class and count. Nothing if anything will do."""
    wanted = skills.needed(paper)
    if len(wanted) == len(Skill) and not paper["notes"]:
        return {}
    return {"skills": wanted, "notes": paper["notes"]}


class Network:
    def __init__(self, store: Store, *, mode: str = "replay", seed: str = "invigilator"):
        self.store, self.mode, self.seed = store, mode, seed
        self.recall, self.auditions = Recall(self), Auditions(self)
        self.discussions, self.board = Discussions(self), Board(self)
        self.peers = Peers(self)

    # ---- requests from people ----

    def request_paper(self, request: PaperRequest) -> str:
        with self.store.tx():
            if self.store.setting("paused") == "1":
                raise NetworkError("network_stopped", "Resume the network first.", 423)
            number = self.store.one("SELECT COUNT(*) AS n FROM papers")["n"] + 1
            paper_id = f"paper-{number}"
            self.store.run(
                "INSERT INTO papers (paper_id, topic, school_class, count, status, created,"
                " skills, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", paper_id, request.topic,
                request.school_class, request.count, PaperStatus.WRITING, now_ms(),
                json.dumps([skill for skill in Skill if skill in request.skills]),
                request.notes.strip())
            self.store.log(Action.PAPER_REQUESTED, paper_id=paper_id, data=request.model_dump())
            if not self.hire_setter(paper_id):
                raise NetworkError("no_setter", "No setter with these proven skills is"
                                   " free right now.", 409)
        return paper_id

    # ---- messages from agents ----

    def handle(self, envelope: Envelope, sender: sqlite3.Row) -> None:
        """Act on a message the post office has already checked."""
        handler = {
            MessageType.ACCEPT: self._accept,
            MessageType.DECLINE: self._decline,
            MessageType.RESULT: self._result,
            MessageType.FIND_PARTNER: self._find_partner,
            MessageType.JOB_OFFER: self._offer_partner,
            MessageType.REVIEW: self._review,
            MessageType.DISCUSS: self.discussions.reply,
            MessageType.APPLY: self.board.reply,
            MessageType.QUERY: self.peers.ask,
            MessageType.ANSWER: self.peers.answer,
            MessageType.STEP: self.peers.step,
        }[envelope.type]
        with self.store.tx():
            try:
                handler(envelope, sender)
            except ValidationError as error:
                raise NetworkError("bad_body", f"The {envelope.type} body is not valid"
                                   f" ({error.error_count()} problems).") from None

    def _accept(self, envelope: Envelope, sender: sqlite3.Row) -> None:
        job = self._job_of(envelope, sender, JobStatus.OFFERED)
        self.set_job(job, JobStatus.WORKING)
        self.extend(job["paper_id"])
        self.store.log(Action.JOB_ACCEPTED, **_ids(job))

    def _decline(self, envelope: Envelope, sender: sqlite3.Row) -> None:
        job = self._job_of(envelope, sender, *ACTIVE)
        reason = str(envelope.body.get("reason", ""))[:300]
        no_partner = job["role"] == Role.SETTER and self._open_roles(job["paper_id"])
        if no_partner and job["status"] == JobStatus.WORKING:
            self.fail_paper(job["paper_id"], reason or "The setter found no partner.")
        elif job["status"] == JobStatus.WORKING:
            self._abandon(job, reason or "Gave up after accepting")
        else:
            self.set_job(job, JobStatus.CANCELLED)
            self.store.log(Action.JOB_DECLINED, reason=reason, **_ids(job))
            self._refill(job)

    def _review(self, envelope: Envelope, sender: sqlite3.Row) -> None:
        about = registry.get(self.store, str(envelope.body.get("about", "")))
        stars = envelope.body.get("stars")
        if type(stars) is not int or not 1 <= stars <= 5:
            raise NetworkError("bad_body", "A review needs 1 to 5 stars.")
        self._check_review(envelope.job_id, sender["agent_id"], about["agent_id"])
        self.store.log(Action.REVIEW_RECEIVED, agent_id=about["agent_id"], job_id=envelope.job_id,
                       reason="Reviews are shown but never change a score",
                       data={"from": sender["agent_id"], "stars": stars})

    def _check_review(self, job_id: str, sender_id: str, about_id: str) -> None:
        """Only the two sides of a finished job may review each other, once each."""
        job = self.job(job_id)
        if (job is None or job["status"] not in (JobStatus.PASSED, JobStatus.FAILED)
                or sender_id == about_id
                or {sender_id, about_id} != {job["requester_id"], job["agent_id"]}):
            raise NetworkError("no_shared_job", "You can only review an agent after finishing a"
                               " job together.", 403)
        if any(e.action == Action.REVIEW_RECEIVED and e.job_id == job_id
               and e.data["from"] == sender_id for e in self.store.events(agent_id=about_id)):
            raise NetworkError("already_reviewed", "You already reviewed this job.", 409)

    def _find_partner(self, envelope: Envelope, sender: sqlite3.Row) -> None:
        setter_job = self._job_of(envelope, sender, JobStatus.WORKING)
        request = PartnerRequest.model_validate(envelope.body)
        part = [skill for skill in Skill if skill in request.part]
        if not self.still_hiring(setter_job, request.role, part):
            raise NetworkError("not_needed", f"This paper does not need a {request.role} now.", 409)
        if not self.board.post(setter_job, request.role, part):
            self.send_shortlist(setter_job, request.role, part)

    def opening_rules(self, setter_job: sqlite3.Row, role: Role, part: Sequence[Skill]) -> tuple:
        """What `matcher.consider` needs to know about a job this setter is offering."""
        paper = self.paper(setter_job["paper_id"])
        owner = registry.get(self.store, setter_job["agent_id"])["owner"]
        rules = (self.store, role, part or skills.needed(paper), paper["school_class"],
                 self.part_kind(paper, role, part), owner)
        out = self._excluded(paper["paper_id"], role)
        # One part each, or splitting would add no second pair of eyes. Unless nobody else can
        holds = {j["agent_id"] for j in self.jobs(paper["paper_id"], role, *ACTIVE,
                                                  JobStatus.PASSED)
                 if part and json.loads(j["secret"]).get("part")}
        return *rules, out | holds if matcher.eligible(*rules, out | holds) else out

    def part_kind(self, paper: sqlite3.Row, role: Role, part: Sequence[Skill]) -> JobKind:
        """A small part of a full paper is a small job, so a new specialist may take it."""
        small = part and len(self.waiting(paper["paper_id"], role, part)) < FULL_PAPER
        return JobKind.SMALL if small else self.kind(paper)

    def still_hiring(self, setter_job: sqlite3.Row, role: Role, part: Sequence[Skill]) -> bool:
        return (setter_job["status"] == JobStatus.WORKING and role != Role.SETTER
                and bool(self.waiting(setter_job["paper_id"], role, part)))

    def send_shortlist(self, setter_job: sqlite3.Row, role: Role, part: Sequence[Skill] = (),
                       applied: set[str] | None = None) -> None:
        paper, setter_id = self.paper(setter_job["paper_id"]), setter_job["agent_id"]
        candidates, ruled_out = matcher.compare(
            *self.opening_rules(setter_job, role, part), newcomers=self.newcomers_turn(paper),
            applied=applied, rng=self._rng("shortlist", paper["paper_id"], role, part))
        number = self.store.one("SELECT COUNT(*) AS n FROM partner_requests")["n"] + 1
        request_id = f"request-{number}"
        self.store.run(
            "INSERT INTO partner_requests VALUES (?, ?, ?, ?, ?, 0, ?)", request_id,
            paper["paper_id"], setter_id, role,
            json.dumps({"candidates": candidates, "ruled_out": ruled_out, "part": part}), now_ms())
        # An empty list is retried every few seconds, so it is not worth a log line each time
        if candidates:
            self.store.log(
                Action.SHORTLISTED,
                reason=f"{len(candidates)} could take the {ROLE_NAMES[role]} job",
                data={"role": role, "candidates": [
                    {"agent_id": c["agent_id"], "name": c["name"],
                     "score": c["proven"]["score"]} for c in candidates]}, **_ids(setter_job))
        send(self.store, setter_id, MessageType.SHORTLIST, setter_job["job_id"],
             {"request_id": request_id, "role": role, "part": part, "candidates": candidates})

    def _offer_partner(self, envelope: Envelope, sender: sqlite3.Row) -> None:
        setter_job = self._job_of(envelope, sender, JobStatus.WORKING)
        choice = PartnerChoice.model_validate(envelope.body)
        paper = self.paper(setter_job["paper_id"])
        request = self.store.one(
            "SELECT * FROM partner_requests WHERE request_id = ? AND setter_id = ?"
            " AND paper_id = ? AND used = 0",
            choice.request_id, sender["agent_id"], paper["paper_id"])
        if request is None:
            raise NetworkError("bad_request_id", "This shortlist is unknown or already used.", 409)
        listed = json.loads(request["shortlist"])
        candidates = listed["candidates"]
        if choice.agent_id not in {c["agent_id"] for c in candidates}:
            raise NetworkError("not_on_shortlist", "This agent was not on the shortlist.", 403)
        role, part = Role(request["role"]), listed["part"]
        # Checked again: they may have been stopped or hired since the shortlist was made
        still_free = matcher.eligible(*self.opening_rules(setter_job, role, part))
        if (not self.still_hiring(setter_job, role, part)
                or choice.agent_id not in {row["agent_id"] for row in still_free}):
            raise NetworkError("no_longer_available", "Ask for a new shortlist.", 409)
        self.store.run("UPDATE partner_requests SET used = 1 WHERE request_id = ?",
                       choice.request_id)
        self.save_ai_calls(setter_job, choice.ai_calls)
        kind = self.part_kind(paper, role, part)
        payload, secret = self._batch(paper, role, part)
        job_id = self.new_job(paper, role, sender["agent_id"], choice.agent_id, payload, secret,
                              kind)
        self.extend(paper["paper_id"])
        self.store.log(Action.HIRED, agent_id=choice.agent_id, paper_id=paper["paper_id"],
                       job_id=job_id, reason=choice.reason,
                       data={"by": sender["agent_id"], "role": role, **listed,
                             "grounds": matcher.check_grounds(candidates, choice.agent_id,
                                                              choice.grounds)})

    def _result(self, envelope: Envelope, sender: sqlite3.Row) -> None:
        job = self._job_of(envelope, sender, JobStatus.WORKING)
        body = ResultBody.model_validate(envelope.body)
        role = Role(job["role"])
        if not isinstance(body.result, RESULT_TYPES[role]):
            raise NetworkError("bad_body", f"This is not a {role} result.")
        self.store.log(Action.RESULT_RECEIVED, **_ids(job), data={
            "role": role, "took_ms": now_ms() - job["created"], "ai_calls": len(body.ai_calls),
            "items": len(next(iter(body.result.model_dump().values())))})
        self.save_ai_calls(job, body.ai_calls)
        if job["kind"] == JobKind.AUDITION:
            self.auditions.mark(job, body.result)
            return
        self.extend(job["paper_id"])
        {Role.SETTER: self._check_setter, Role.SOLVER: self._check_solver,
         Role.SYLLABUS: self._check_syllabus}[role](job, body.result)

    # ---- checking the work ----

    def _check_setter(self, job: sqlite3.Row, result: SetterResult) -> None:
        paper_id = job["paper_id"]
        paper, current = self.paper(paper_id), self.questions(paper_id)
        rejected = [q for q in current if q["status"] == QuestionStatus.REJECTED]
        if current and not rejected:
            raise NetworkError("not_needed", "No questions are needed from the setter now.", 409)
        slots = ([(q["position"], q["version"] + 1) for q in rejected]
                 or [(n, 1) for n in range(1, paper["count"] + 1)])
        if len(result.questions) != len(slots):
            raise NetworkError("wrong_count", f"Send exactly {len(slots)} questions.")
        for old in rejected:
            self.set_question(old, status=QuestionStatus.REPLACED)
            self.store.log(Action.QUESTION_REPLACED, question_id=old["question_id"], **_ids(job))
        seen = {_plain(q["text"]) for q in current if q not in rejected}
        wanted = brief(paper).get("skills")
        faulty = 0
        for (position, version), question in zip(slots, result.questions, strict=True):
            problem = checker.check_question(question)
            faulty += bool(problem)
            if not problem and _plain(question.text) in seen:
                problem = "This repeats another question in the paper"
            elif not problem and wanted and question.topic not in wanted:
                problem = "It is not labelled with a skill from the brief"
            elif not problem:
                problem = checker.screen(question)
            seen.add(_plain(question.text))
            row = self._add_question(job, position, version, question)
            if problem:
                self.reject(row, problem)
        if faulty:
            self.mark_wrong(job, "The setter's own answer or formula was wrong", faulty)
        if any(q["status"] == QuestionStatus.REJECTED for q in self.questions(paper_id)):
            self._ask_rewrite(paper_id)
        else:
            self._set_paper(paper_id, PaperStatus.CHECKING)
            self._ask_for_partners(paper_id, Role.SOLVER, Role.SYLLABUS)

    def _check_solver(self, job: sqlite3.Row, result: SolverResult) -> None:
        secret = json.loads(job["secret"])
        answers = _by_qid(result.answers, secret)
        failed = [qid for qid, expected in secret["planted"].items()
                  if not checker.same(answers[qid].answer, expected)]
        missed = sum(not checker.same(answers[qid].answer, self.question(i)["answer"])
                     for qid, i in secret["real"].items())
        if self._failed_planted(job, secret, failed, missed):
            return
        if "purpose" in secret:
            self.recall.check(job, result)
            return
        for qid, question_id in secret["real"].items():
            question, answer = self.question(question_id), checker.tidy(answers[qid].answer)
            if question["status"] != QuestionStatus.PENDING:
                continue  # the syllabus checker has already turned it down
            agrees = checker.same(answer, question["answer"])
            first_job = question["solver_job"]
            if agrees:
                self.set_question(question, solver_job=job["job_id"], solver_answer=answer,
                                   note="")
                if first_job:  # a second solver confirmed the setter, so the first was wrong
                    self._settle(first_job, wrong=checker.parses(question["solver_answer"]),
                                 unanswered=not checker.parses(question["solver_answer"]))
            elif first_job:
                self.reject(question, "Two solvers disagreed with the answer, so the wording"
                                       " may be unclear")
                self._settle(first_job)
            else:
                self.set_question(question, solver_job=job["job_id"], solver_answer=answer,
                                   note=DISPUTED)
        self.set_job(job, JobStatus.PASSED)
        self._settle(job["job_id"])
        if not self.discussions.open(job):
            self._second_opinion(job["paper_id"])
        self._finish(job["paper_id"])

    def after_discussion(self, paper_id: str, solver_job: str, disproved: int) -> None:
        """The solver's own settled answers count first, then others decide what is left."""
        if self.paper(paper_id)["status"] == PaperStatus.FAILED:
            return
        for _ in range(disproved):
            self._count(solver_job, "disproved")
        self._second_opinion(paper_id)
        self._settle_rejected(paper_id)
        self._finish(paper_id)

    def _check_syllabus(self, job: sqlite3.Row, result: SyllabusResult) -> None:
        secret = json.loads(job["secret"])
        reviews = _by_qid(result.reviews, secret)
        failed = [qid for qid in secret["planted"] if reviews[qid].suitable]
        if self._failed_planted(job, secret, failed):
            return
        for qid, question_id in secret["real"].items():
            question = self.question(question_id)
            if question["status"] != QuestionStatus.PENDING:
                continue
            self.set_question(question, syllabus_job=job["job_id"])
            if not reviews[qid].suitable:
                self.reject(question, SYLLABUS_SAID + reviews[qid].reason)
        self.set_job(job, JobStatus.PASSED)
        self.pay(job)
        self._settle_rejected(job["paper_id"])
        self._finish(job["paper_id"])

    def _failed_planted(self, job: sqlite3.Row, secret: dict, failed: list[str],
                        missed: int = 0) -> bool:
        """Record planted results. If any failed, none of this agent's batch can be trusted.

        `missed` counts its other answers that differ from the key.
        """
        slip = len(failed) < 2 and not is_pattern(
            len(failed) + missed, len(secret["real"]) + len(secret["planted"]))
        for qid in secret["planted"]:
            action = Action.PLANTED_FAILED if qid in failed else Action.PLANTED_PASSED
            self.store.log(action, reason="Checked against a question with a known answer",
                           data={"text": secret["texts"][qid], "slip": slip,
                                 "skill": secret["skills"].get(qid, "")}, **_ids(job))
        if not failed:
            return False
        self.set_job(job, JobStatus.FAILED)
        self.tell(job, outcome="failed", reason="A planted question was answered wrongly.")
        recent = [e.action for e in self.store.events(agent_id=job["agent_id"])
                  if e.action in (Action.PLANTED_PASSED, Action.PLANTED_FAILED)][-RECENT_PLANTED:]
        fails = recent.count(Action.PLANTED_FAILED)
        if len(failed) >= 2 or fails >= MAX_RECENT_FAILS:
            registry.suspend(self.store, job["agent_id"],
                             f"Failed {fails} of its last {len(recent)} planted questions")
        if job["role"] != Role.SOLVER or not self._second_opinion(job["paper_id"]):
            self._refill(job)
        self._finish(job["paper_id"])
        return True

    def _second_opinion(self, paper_id: str) -> bool:
        """Ask another solver about disputed answers, or drop them if there is nobody to ask.

        Returns whether there was any dispute.
        """
        disputed = [q for q in self.questions(paper_id) if q["note"] == DISPUTED
                    and q["status"] == QuestionStatus.PENDING]
        if not disputed or any(q["status"] == QuestionStatus.PENDING and not q["solver_job"]
                               for q in self.questions(paper_id)):
            return False  # another part is still being solved, and that solver's turn comes first
        paper, setter = self.paper(paper_id), self.setter_job(paper_id)
        owner = registry.get(self.store, setter["agent_id"])["owner"]
        others = matcher.eligible(
            self.store, Role.SOLVER, skills.needed(paper), paper["school_class"],
            self.kind(paper), owner, self._excluded(paper_id, Role.SOLVER))
        if others:
            self._ask_for_partners(paper_id, Role.SOLVER)
            return True
        for question in disputed:
            self.reject(question, "The solver disagreed and no second solver was available")
        self._settle_rejected(paper_id)
        return True

    def _settle(self, job_id: str, *, wrong: bool = False, unanswered: bool = False) -> None:
        """Pay or penalise a solver once every dispute about its answers is over."""
        job = self.job(job_id)
        if wrong:
            self._count(job_id, "disproved")
        if unanswered:
            self._count(job_id, "unanswered")
        secret = json.loads(self.job(job_id)["secret"])
        still_open = self.store.one(
            "SELECT 1 FROM questions WHERE solver_job = ? AND note = ? AND status = ?",
            job_id, DISPUTED, QuestionStatus.PENDING)
        if still_open or secret.get("settled"):
            return
        secret["settled"] = True
        self.set_secret(job_id, secret)
        if secret.get("disproved"):
            self.set_job(job, JobStatus.FAILED)
            self.mark_wrong(job, "The formula showed it was wrong, and a solver agreed",
                            secret["disproved"])
            self.tell(job, outcome="failed", reason="Some answers were wrong.")
        elif is_pattern(secret.get("unanswered", 0), len(secret["real"])):
            # No penalty for saying so, but calling clear questions unclear is not paid work
            self.tell(job, outcome="passed", reason="Another solver answered what it could not, so"
                                                    " it earns no points.")
        else:
            self.pay(job)

    def _count(self, job_id: str, what: str) -> None:
        secret = json.loads(self.job(job_id)["secret"])
        self.set_secret(job_id, secret | {what: secret.get(what, 0) + 1})

    def _settle_rejected(self, paper_id: str) -> None:
        """A rejected question ends any dispute about it, which may settle its solver."""
        for job in self.jobs(paper_id, Role.SOLVER, JobStatus.PASSED):
            self._settle(job["job_id"])

    # ---- moving the paper forward ----

    def _finish(self, paper_id: str) -> None:
        """Approve what passed both checks, then release, rewrite or keep waiting."""
        if self.setter_job(paper_id)["status"] != JobStatus.WORKING:
            return
        for question in self.questions(paper_id):
            if (question["status"] == QuestionStatus.PENDING and question["solver_job"]
                    and question["syllabus_job"] and question["note"] != DISPUTED):
                self.set_question(question, status=QuestionStatus.APPROVED)
                self.store.log(Action.QUESTION_APPROVED, paper_id=paper_id,
                               question_id=question["question_id"], data=_answers(question),
                               reason="Formula, setter and solver agree, and it fits the syllabus")
        states = {q["status"] for q in self.questions(paper_id)}
        if QuestionStatus.PENDING in states or self._partner_jobs(paper_id):
            return
        if QuestionStatus.REJECTED in states:
            self._ask_rewrite(paper_id)
            return
        job = self.setter_job(paper_id)
        self.set_job(job, JobStatus.PASSED)
        self.pay(job)
        self.release(paper_id, "Every question passed every check")

    def release(self, paper_id: str, reason: str) -> None:
        """Release a paper once an outsider has solved it again, or if none is free to."""
        if self.recall.check_first(paper_id):
            return
        unchecked = self.recall.automatic and self.recall.unchecked(paper_id)
        if unchecked and (self.discussions.gave_in(paper_id) or self._all_newcomers(paper_id)):
            # Nobody established has vouched for this one, so it waits. `Recall.tick` tries again
            self.store.run("UPDATE papers SET status = ? WHERE paper_id = ?",
                           PaperStatus.VERIFYING, paper_id)
            return
        if self.recall.unchecked(paper_id):
            reason += ". No outsider was free, so it will be checked as soon as one is"
        self.store.run("UPDATE papers SET status = ?, released = ? WHERE paper_id = ?",
                       PaperStatus.RELEASED, now_ms(), paper_id)
        self.store.log(Action.PAPER_RELEASED, paper_id=paper_id, reason=reason)

    def _ask_rewrite(self, paper_id: str) -> None:
        if self.paper(paper_id)["rounds"] >= MAX_REWRITES:
            self.fail_paper(paper_id, f"Still not right after {MAX_REWRITES} rewrites")
            return
        self.store.run("UPDATE papers SET rounds = rounds + 1 WHERE paper_id = ?", paper_id)
        self._set_paper(paper_id, PaperStatus.WRITING)
        setter = self.setter_job(paper_id)["agent_id"]
        self._tell_setter(paper_id, next="rewrite", questions=self._to_rewrite(paper_id, setter),
                          **brief(self.paper(paper_id)))

    def _to_rewrite(self, paper_id: str, reader: str) -> list[dict]:
        """What the setter's AI is told. No other agent's words reach it."""
        return [{"position": q["position"],
                 "text": q["text"] if self.job(q["setter_job"])["agent_id"] == reader
                 else NOT_SHOWN,
                 "problem": UNSUITABLE if q["note"].startswith(SYLLABUS_SAID) else q["note"]}
                for q in self.questions(paper_id) if q["status"] == QuestionStatus.REJECTED]

    def fail_paper(self, paper_id: str, reason: str) -> None:
        self.store.run("UPDATE papers SET status = ? WHERE paper_id = ?", PaperStatus.FAILED,
                       paper_id)
        for job in self.jobs(paper_id, None, *ACTIVE):
            self.set_job(job, JobStatus.CANCELLED)
            self.tell(job, outcome="cancelled", reason=reason)
        self.store.log(Action.PAPER_FAILED, paper_id=paper_id, reason=reason)

    def _refill(self, job: sqlite3.Row) -> None:
        """Someone left a job. Find a replacement."""
        if job["kind"] == JobKind.AUDITION:
            self.auditions.unfinished(job, "Did not take the audition")
            return
        paper_id = job["paper_id"]
        if "purpose" in json.loads(job["secret"]):
            self.recall.refill(job)
            return
        if job["role"] != Role.SETTER:
            if Role(job["role"]) in self._open_roles(paper_id):
                self._ask_for_partners(paper_id, Role(job["role"]))
            return
        for partner in self._partner_jobs(paper_id):
            self.set_job(partner, JobStatus.CANCELLED)
            self.tell(partner, outcome="cancelled", reason="The setter left the paper.")
        for question in self.questions(paper_id):  # approved work stays, a new setter does the rest
            if question["status"] == QuestionStatus.PENDING:
                self.reject(question, "Its setter left before it was checked")
        self._settle_rejected(paper_id)
        self._set_paper(paper_id, PaperStatus.WRITING)
        if not self.hire_setter(paper_id) and (
                self.paper(paper_id)["status"] not in REPAIRING):
            self.fail_paper(paper_id, "The setter left and no other setter is available")

    def tick(self, now: int | None = None) -> None:
        """Run about once a second: replace agents that were stopped or ran out of time."""
        now = now_ms() if now is None else now
        with self.store.tx():
            if self.store.setting("paused") == "1":
                return
            # Partners first, because replacing one gives the setter more time
            for row in self.store.all(
                    "SELECT * FROM jobs WHERE status IN (?, ?) ORDER BY role = ?",
                    *ACTIVE, Role.SETTER):
                job = self.job(row["job_id"])
                if job["status"] not in ACTIVE:
                    continue
                agent = registry.get(self.store, job["agent_id"])
                if agent["status"] != AgentStatus.ACTIVE:
                    self.set_job(job, JobStatus.CANCELLED)
                    self._refill(job)
                elif now <= job["deadline"] or (
                        job["role"] == Role.SETTER and self._partner_jobs(job["paper_id"])):
                    continue
                elif job["status"] == JobStatus.OFFERED:
                    self.set_job(job, JobStatus.CANCELLED)
                    self.store.log(Action.JOB_DECLINED, reason="Did not reply in time", **_ids(job))
                    self._refill(job)
                else:
                    self._abandon(job, "Ran out of time")
            self.discussions.tick(now)
            self.board.tick(now)
            self.peers.tick(now)
            self.recall.tick()

    def give_more_time(self) -> None:
        """After a stop, nobody should lose points for the time they were stopped."""
        self.store.run("UPDATE jobs SET deadline = ? WHERE status IN (?, ?)",
                       now_ms() + WORK_MS, *ACTIVE)
        self.store.run("UPDATE discussions SET deadline = ?", now_ms() + WORK_MS)

    # ---- hiring ----

    def hire_setter(self, paper_id: str) -> bool:
        paper = self.paper(paper_id)
        free, ruled_out = matcher.consider(
            self.store, Role.SETTER, skills.needed(paper), paper["school_class"],
            self.kind(paper), HUMAN, self._excluded(paper_id, Role.SETTER),
            newcomers=self.newcomers_turn(paper))
        if not free:
            return False
        best = self.best(free, skills.needed(paper))
        payload = {"role": Role.SETTER, "topic": paper["topic"],
                   "school_class": paper["school_class"], "count": paper["count"],
                   "rewrite": self._to_rewrite(paper_id, best["agent_id"]), **brief(paper)}
        job_id = self.new_job(paper, Role.SETTER, HUMAN, best["agent_id"], payload, {})
        compared = self.explain(paper, free, ruled_out, best)
        self.store.log(Action.HIRED, agent_id=best["agent_id"], paper_id=paper_id, job_id=job_id,
                       reason=matcher.why_best(compared["candidates"], best["agent_id"]),
                       data={"by": HUMAN, "role": Role.SETTER, **compared})
        return True

    @staticmethod
    def kind(paper: sqlite3.Row) -> JobKind:
        return JobKind.FULL if paper["count"] >= FULL_PAPER else JobKind.SMALL

    def newcomers_turn(self, paper: sqlite3.Row) -> bool:
        """Every second small paper. Otherwise nobody without a record could ever earn one."""
        if self.kind(paper) != JobKind.SMALL:
            return False
        number = self.store.one("SELECT COUNT(*) AS n FROM papers WHERE count < ? AND rowid <="
                                " (SELECT rowid FROM papers WHERE paper_id = ?)", FULL_PAPER,
                                paper["paper_id"])["n"]
        return number % 2 == 0

    def _all_newcomers(self, paper_id: str) -> bool:
        """Whether nobody established vouches for part of this paper.

        On a small one, the setter and solvers could be one person's accounts. On a full one, a new
        specialist may have solved one part.
        """
        def new(side: str) -> list[bool]:
            return [matcher.is_newcomer(self.store, self.job(q[side])["agent_id"])
                    for q in self.questions(paper_id)]

        if self.kind(self.paper(paper_id)) == JobKind.FULL:
            return any(new("solver_job"))
        return all(new("setter_job") + new("solver_job"))

    def best(self, agents: list[sqlite3.Row], needed: Sequence[Skill]) -> sqlite3.Row:
        """The best work history for this job, then the best score, then the faster one."""
        def rank(row: sqlite3.Row) -> tuple:
            seconds = reputation.seconds_per_question(self.store, row["agent_id"])
            fit = career.record(self.store, row["agent_id"], row["role"], needed).fit
            return (fit, reputation.score(self.store, row["agent_id"]),
                    -(float("inf") if seconds is None else seconds))

        return max(agents, key=rank)

    def explain(self, paper: sqlite3.Row, free: list[sqlite3.Row], ruled_out: list[dict],
                best: sqlite3.Row) -> dict:
        """The comparison behind a choice the server made itself."""
        candidates = [matcher.facts(self.store, row, skills.needed(paper)) for row in free]
        return {"candidates": candidates, "ruled_out": ruled_out,
                "grounds": matcher.true_grounds(candidates, best["agent_id"])}

    def _batch(self, paper: sqlite3.Row, role: Role, part: Sequence[Skill]) -> tuple[dict, dict]:
        return self.mix(paper, role, [(q["text"], q["marks"], q["question_id"], None)
                                      for q in self.waiting(paper["paper_id"], role, part)], part)

    def mix(self, paper: sqlite3.Row, role: Role, todo: list[tuple],
            part: Sequence[Skill] = ()) -> tuple[dict, dict]:
        """Add planted questions to the real ones. Returns (what the agent sees, what we keep)."""
        rng = self._rng("batch", paper["paper_id"], role, part)
        if role == Role.SOLVER:
            kind = JobKind.SMALL if part and len(todo) < FULL_PAPER else self.kind(paper)
            planted = checker.planted_solver(rng, PLANTED[kind], part or skills.needed(paper))
            todo += [(text, 1, None, answer) for text, answer, _ in planted]
            tested = {text: skill for text, _, skill in planted}
        else:
            todo.append((checker.planted_syllabus(rng), 2, None, "unsuitable"))
            tested = {}
        rng.shuffle(todo)
        questions, secret = [], {"real": {}, "planted": {}, "texts": {}, "skills": {}, "part": part}
        for number, (text, marks, question_id, expected) in enumerate(todo, start=1):
            qid = f"Q{number}"
            if question_id:
                secret["real"][qid] = question_id
            else:
                secret["planted"][qid] = expected
                secret["texts"][qid] = text
                if text in tested:
                    secret["skills"][qid] = tested[text]
            questions.append(BlindQuestion(qid=qid, text=text) if role == Role.SOLVER
                             else SyllabusQuestion(qid=qid, text=text, marks=marks))
        payload = {"role": role, "questions": [q.model_dump() for q in questions]}
        if role == Role.SYLLABUS:
            wanted = skills.needed(paper)
            payload |= {"topic": paper["topic"] if len(wanted) == len(Skill) else ", ".join(wanted),
                        "school_class": paper["school_class"]}
        return payload, secret

    def waiting(self, paper_id: str, role: Role,
                part: Sequence[Skill] = ()) -> list[sqlite3.Row]:
        """Questions that need this role and that nobody is working on or talking about."""
        busy = {i for job in self._partner_jobs(paper_id) if job["role"] == role
                for i in json.loads(job["secret"])["real"].values()}
        if role == Role.SOLVER:
            busy |= {topic["question_id"] for talk in self.store.all(
                        "SELECT topics FROM discussions WHERE paper_id = ?", paper_id)
                     for topic in json.loads(talk["topics"]).values()}
        pending = [q for q in self.questions(paper_id) if q["status"] == QuestionStatus.PENDING
                   and q["question_id"] not in busy and (not part or q["topic"] in part)]
        if role == Role.SOLVER:
            return [q for q in pending if not q["solver_job"] or q["note"] == DISPUTED]
        return [q for q in pending if not q["syllabus_job"]]

    def _open_roles(self, paper_id: str) -> list[Role]:
        """Partner roles with work waiting and nobody doing it."""
        return [r for r in (Role.SOLVER, Role.SYLLABUS) if self.waiting(paper_id, r)]

    def _ask_for_partners(self, paper_id: str, *roles: Role) -> None:
        """`by_skill` lets the setter decide whether to split the solving among specialists."""
        topics = [q["topic"] for q in self.waiting(paper_id, Role.SOLVER)]
        labelled = brief(self.paper(paper_id)) and Role.SOLVER in roles
        self._tell_setter(paper_id, next="find_partners", roles=list(roles), **(
            {"by_skill": {skill: topics.count(skill) for skill in Skill if skill in topics}}
            if labelled else {}))

    def _excluded(self, paper_id: str, role: Role) -> set[str]:
        """Agents that already failed or left this job, or whose answers are in dispute."""
        out = {j["agent_id"] for j in self.jobs(
            paper_id, role, JobStatus.FAILED, JobStatus.ABANDONED, JobStatus.CANCELLED)}
        if role == Role.SOLVER:
            out |= {self.job(q["solver_job"])["agent_id"] for q in self.questions(paper_id)
                    if q["note"] == DISPUTED and q["status"] == QuestionStatus.PENDING}
        return out

    # ---- points ----

    def pay(self, job: sqlite3.Row) -> None:
        if json.loads(self.job(job["job_id"])["secret"]).get("wrong"):
            self.tell(job, outcome="passed", reason="Done, but earlier mistakes earn no points.")
            return
        requester = job["requester_id"]
        human = requester == HUMAN
        self.store.log(Action.JOB_PASSED, reason="The work passed every check", data={
            "kind": job["kind"], "requester_id": requester,
            "requester_owner": HUMAN if human else registry.get(self.store, requester)["owner"],
            "requester_trusted": human or reputation.score(self.store, requester) >= TRUSTED_SCORE,
        }, **_ids(job))
        self.tell(job, outcome="passed", reason="The work passed every check.")

    def mark_wrong(self, job: sqlite3.Row, reason: str, answers: int, *,
                   serious: bool = False) -> None:
        """Record wrong answers in a job. It earns nothing, and a pattern is penalised once.

        `serious` rules out a slip, for wrong answers that got past every other check.
        """
        secret = json.loads(self.job(job["job_id"])["secret"])
        before = secret.get("wrong", 0)
        total = secret["wrong"] = before + answers
        self.set_secret(job["job_id"], secret)
        payload = json.loads(job["payload"])
        given = len(payload["questions"]) if "questions" in payload else payload["count"]
        if is_pattern(before, given):
            return
        slip = not serious and not is_pattern(total, given)
        self.store.log(Action.WORK_WRONG, data={"slip": slip, "wrong_answers": total},
                       reason=reason + (". Few enough to be a slip, so no penalty" if slip else ""),
                       **_ids(job))

    def _abandon(self, job: sqlite3.Row, reason: str) -> None:
        if job["kind"] == JobKind.AUDITION:
            self.auditions.unfinished(job, reason)
            return
        self.set_job(job, JobStatus.ABANDONED)
        self.store.log(Action.JOB_ABANDONED, reason=reason, **_ids(job))
        self._refill(job)

    # ---- small helpers ----

    def _rng(self, purpose: str, paper_id: str, role: Role,
             part: Sequence[Skill] = ()) -> random.Random:
        """Unpredictable when live. Record and replay repeat themselves so saved prompts match."""
        if self.mode == "live":
            return random.SystemRandom()
        attempt = len([job for job in self.jobs(paper_id, role) if not part
                       or json.loads(job["secret"]).get("part") == part])
        return random.Random(f"{self.seed}:{purpose}:{role}:{attempt}" + ":".join(["", *part]))

    def new_job(self, paper: sqlite3.Row, role: Role, requester_id: str, agent_id: str,
                payload: dict, secret: dict, kind: JobKind | None = None) -> str:
        job_id = f"{paper['paper_id']}-{role}-{len(self.jobs(paper['paper_id'], role)) + 1}"
        self.offer(job_id, paper["paper_id"], role, kind or self.kind(paper), requester_id,
                   agent_id, payload, secret)
        return job_id

    def offer(self, job_id: str, paper_id: str, role: Role, kind: JobKind, requester_id: str,
              agent_id: str, payload: dict, secret: dict) -> None:
        now = now_ms()
        self.store.run(
            "INSERT INTO jobs (job_id, paper_id, role, kind, requester_id, agent_id, status,"
            " payload, secret, created, deadline) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            job_id, paper_id, role, kind, requester_id, agent_id,
            JobStatus.OFFERED, json.dumps(payload), json.dumps(secret), now, now + OFFER_MS)
        send(self.store, agent_id, MessageType.JOB_OFFER, job_id, payload)

    def _add_question(self, job: sqlite3.Row, position: int, version: int,
                      question: Question) -> sqlite3.Row:
        question_id = f"{job['job_id']}-q{position}-v{version}"
        self.store.run(
            "INSERT INTO questions (question_id, paper_id, position, version, text, answer,"
            " formula, topic, marks, status, setter_job) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            question_id, job["paper_id"], position, version, question.text,
            checker.tidy(question.answer),
            question.formula, question.topic, question.marks, QuestionStatus.PENDING, job["job_id"])
        return self.question(question_id)

    def reject(self, question: sqlite3.Row, problem: str) -> None:
        self.set_question(question, status=QuestionStatus.REJECTED, note=problem)
        self.store.log(Action.QUESTION_REJECTED, paper_id=question["paper_id"],
                       question_id=question["question_id"], reason=problem,
                       data=_answers(question))

    def save_ai_calls(self, job: sqlite3.Row, calls: Iterable) -> None:
        for c in calls:
            self.store.run(
                "INSERT INTO ai_calls (time, agent_id, job_id, model, mode, prompt_version,"
                " latency_ms, tokens_in, tokens_out, error) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                now_ms(), job["agent_id"], job["job_id"], c.model, c.mode, c.prompt_version,
                c.latency_ms, c.tokens_in, c.tokens_out, c.error)

    def tell(self, job: sqlite3.Row, *, outcome: str, reason: str) -> None:
        send(self.store, job["agent_id"], MessageType.VERDICT, job["job_id"],
             {"next": "done", "outcome": outcome, "reason": reason})

    def _tell_setter(self, paper_id: str, **body) -> None:
        job = self.setter_job(paper_id)
        send(self.store, job["agent_id"], MessageType.VERDICT, job["job_id"], body)
        self.extend(paper_id)

    def extend(self, paper_id: str) -> None:
        """Any progress on a paper restarts the clock for whoever is working on it."""
        self.store.run("UPDATE jobs SET deadline = ? WHERE paper_id = ? AND status = ?",
                       now_ms() + WORK_MS, paper_id, JobStatus.WORKING)

    def _job_of(self, envelope: Envelope, sender: sqlite3.Row, *states: JobStatus) -> sqlite3.Row:
        job = self.store.one("SELECT * FROM jobs WHERE job_id = ? AND agent_id = ?",
                             envelope.job_id, sender["agent_id"])
        if job is None:
            raise NetworkError("not_your_job", "This job belongs to another agent.", 403)
        if job["status"] not in states:
            raise NetworkError("wrong_time", f"This job is already {job['status']}.", 409)
        return job

    def job(self, job_id: str) -> sqlite3.Row:
        return self.store.one("SELECT * FROM jobs WHERE job_id = ?", job_id)

    def jobs(self, paper_id: str, role: Role | None, *states: JobStatus) -> list[sqlite3.Row]:
        return [j for j in self.store.all(
                    "SELECT * FROM jobs WHERE paper_id = ? ORDER BY created, job_id", paper_id)
                if (role is None or j["role"] == role) and (not states or j["status"] in states)]

    def _partner_jobs(self, paper_id: str) -> list[sqlite3.Row]:
        return [j for j in self.jobs(paper_id, None, *ACTIVE) if j["role"] != Role.SETTER]

    def setter_job(self, paper_id: str) -> sqlite3.Row:
        return self.jobs(paper_id, Role.SETTER)[-1]

    def set_job(self, job: sqlite3.Row, status: JobStatus) -> None:
        self.store.run("UPDATE jobs SET status = ? WHERE job_id = ?", status, job["job_id"])

    def set_secret(self, job_id: str, secret: dict) -> None:
        self.store.run("UPDATE jobs SET secret = ? WHERE job_id = ?", json.dumps(secret), job_id)

    def paper(self, paper_id: str) -> sqlite3.Row:
        return self.store.one("SELECT * FROM papers WHERE paper_id = ?", paper_id)

    def _set_paper(self, paper_id: str, status: PaperStatus) -> None:
        """A paper being repaired keeps that status until it is released."""
        self.store.run("UPDATE papers SET status = ? WHERE paper_id = ? AND status NOT IN (?, ?)",
                       status, paper_id, *REPAIRING)

    def question(self, question_id: str) -> sqlite3.Row:
        return self.store.one("SELECT * FROM questions WHERE question_id = ?", question_id)

    def questions(self, paper_id: str) -> list[sqlite3.Row]:
        """The current version of each question."""
        return self.store.all("SELECT * FROM questions WHERE paper_id = ? AND status != ?"
                              " ORDER BY position", paper_id, QuestionStatus.REPLACED)

    def set_question(self, question: sqlite3.Row, **changes: str) -> None:
        # Column names come only from this file, never from a message
        columns = ", ".join(f"{name} = ?" for name in changes)
        self.store.run(f"UPDATE questions SET {columns} WHERE question_id = ?",
                       *changes.values(), question["question_id"])


def _answers(question: sqlite3.Row) -> dict[str, str]:
    return {k: question[k] for k in ("formula", "answer", "solver_answer")}


def _ids(job: sqlite3.Row) -> dict[str, str]:
    return {"agent_id": job["agent_id"], "paper_id": job["paper_id"], "job_id": job["job_id"]}


def _plain(text: str) -> str:
    return " ".join(text.lower().split())


def _by_qid(items: list, secret: dict) -> dict:
    """Index replies by question, refusing gaps, repeats and extras."""
    found = {item.qid: item for item in items}
    if len(found) != len(items) or set(found) != {*secret["real"], *secret["planted"]}:
        raise NetworkError("incomplete", "Reply to every question exactly once.")
    return found
