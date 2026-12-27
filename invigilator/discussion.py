"""Agents settle a disagreement by showing each other their working.

They exchange sums, never free text, so nobody can slip in instructions, and the server works out
every sum again. Talking can persuade an agent of something false, so a solver that gives in never
approves a paper by itself: an outsider must solve that paper before it is released.
"""
import json
import re
import sqlite3
from fractions import Fraction
from typing import TYPE_CHECKING

from invigilator import checker, registry
from invigilator.contracts import (
    Action,
    AgentStatus,
    DiscussBody,
    DiscussTurn,
    Envelope,
    MessageType,
    NetworkError,
    QuestionStatus,
    Role,
)
from invigilator.db import now_ms
from invigilator.postoffice import send

if TYPE_CHECKING:
    from invigilator.jobs import Network

TURN_MS = 60_000
SOLVER, SETTER, AGAIN = "solver", "setter", "again"  # whose turn it is


def value(working: str) -> Fraction | None:
    try:
        return checker.evaluate(working)
    except ValueError:
        return None


def same_numbers(old: str, new: str) -> bool:
    """A new wording may not add, drop or change a number, so it cannot give the answer away."""
    def numbers(text: str) -> list[str]:
        return sorted(re.findall(r"\d+(?:\.\d+)?", text.replace(",", "")))

    return numbers(old) == numbers(new)


class Discussions:
    on = True  # tests and evals with scripted agents, which have no opinions, turn this off

    def __init__(self, network: "Network"):
        self.net, self.store = network, network.store

    def open(self, job: sqlite3.Row) -> bool:
        """Start one about every answer in this solver's job that differs from the key."""
        questions = [q["question_id"] for q in self.net.questions(job["paper_id"])
                     if q["solver_job"] == job["job_id"] and self._in_dispute(q)]
        if not (self.on and questions and self._here(job["agent_id"])):
            return False
        topics = {f"D{n}": {"question_id": question_id}
                  for n, question_id in enumerate(questions, start=1)}
        self.store.run("INSERT INTO discussions VALUES (?, ?, ?, ?, ?)", job["job_id"],
                       job["paper_id"], SOLVER, now_ms() + TURN_MS, json.dumps(topics))
        self.store.log(Action.DISCUSSION_OPENED, agent_id=job["agent_id"],
                       paper_id=job["paper_id"], job_id=job["job_id"],
                       reason=f"Its answers differ from the setter's on {len(questions)}"
                              f" question{'s' if len(questions) > 1 else ''}",
                       data={"with": self.net.setter_job(job["paper_id"])["agent_id"]})
        self._ask(job["job_id"], SOLVER, topics, topics)
        return True

    def reply(self, envelope: Envelope, sender: sqlite3.Row) -> None:
        talk = self.store.one("SELECT * FROM discussions WHERE job_id = ?", envelope.job_id)
        if talk is None or sender["agent_id"] != self._speaker(talk):
            raise NetworkError("not_your_turn", "There is no discussion waiting for you.", 409)
        body = DiscussBody.model_validate(envelope.body)
        topics, turns = json.loads(talk["topics"]), {turn.qid: turn for turn in body.turns}
        asked = [qid for qid, topic in topics.items() if topic.get("ask") == talk["stage"]]
        if len(turns) != len(body.turns) or set(turns) != set(asked):
            raise NetworkError("incomplete", "Reply to every question exactly once.")
        self.net.save_ai_calls(self.net.job(talk["job_id"]) if talk["stage"] != SETTER
                               else self.net.setter_job(talk["paper_id"]), body.ai_calls)
        self.net.extend(talk["paper_id"])
        for qid in asked:
            topics[qid].pop("ask")
            question = self.net.question(topics[qid]["question_id"])
            if self._in_dispute(question):
                self._hear(talk["stage"], topics[qid], question, turns[qid], sender)
        following = {SOLVER: SETTER, SETTER: AGAIN}.get(talk["stage"])
        waiting = [qid for qid, topic in topics.items() if topic.get("next") == following]
        if following and waiting and self._here(self._speaker({**dict(talk), "stage": following})):
            self._ask(talk["job_id"], following, topics, waiting)
        else:
            self._close(talk, topics)

    def tick(self, now: int) -> None:
        for talk in self.store.all("SELECT * FROM discussions"):
            if talk["deadline"] < now or not self._here(self._speaker(talk)):
                self._close(talk, json.loads(talk["topics"]))

    def gave_in(self, paper_id: str) -> bool:
        """Whether a solver changed its answer to the setter's on a question still in the paper."""
        current = {q["question_id"] for q in self.net.questions(paper_id)}
        return any(e.action == Action.DISCUSSION_TURN and e.data.get("gave_in")
                   and e.question_id in current for e in self.store.events(paper_id=paper_id))

    # ---- one turn ----

    def _hear(self, stage: str, topic: dict, question: sqlite3.Row, turn: DiscussTurn,
              sender: sqlite3.Row) -> None:
        said, key = value(turn.working), question["answer"]
        agrees = said is not None and checker.same(str(said), key)
        outcome, data = "", {}
        if stage == SOLVER:
            if agrees:
                topic["end"], outcome = "solver", "It now agrees with the setter"
                data = {"gave_in": True}
            elif turn.stance == "unclear":
                topic |= {"next": SETTER, "unclear": True}
                outcome = "It says the wording is unclear"
            elif said is not None:
                topic |= {"next": SETTER, "working": turn.working}
                outcome = f"It stands by {checker.tidy(str(said))}"
            else:
                outcome = "It gave no working that can be checked"
        elif stage == SETTER:
            theirs = value(topic.get("working", ""))
            if turn.stance == "change" and said is not None and said == theirs:
                topic["end"], outcome = "setter", "It admits that its own answer was wrong"
            elif turn.stance == "reword" and topic.get("unclear") and self._may_reword(
                    question, turn.text):
                topic["next"] = AGAIN
                self.net.set_question(question, text=turn.text.strip())
                outcome, data = "It reworded the question", {"before": question["text"],
                                                             "after": turn.text.strip()}
            else:
                outcome = f"It stands by {key}"
        elif agrees:  # solved again from the new wording, without seeing the setter's working
            topic["end"], outcome = "reworded", "It gets the setter's answer from the new wording"
            data = {"gave_in": True}  # it had seen the setter's working by then
        else:
            outcome = "The new wording did not settle it"
        self.store.log(Action.DISCUSSION_TURN, agent_id=sender["agent_id"],
                       paper_id=question["paper_id"], question_id=question["question_id"],
                       job_id=question["solver_job"], reason=outcome,
                       data={**data, "working": turn.working})

    def _may_reword(self, question: sqlite3.Row, text: str) -> bool:
        taken = {" ".join(q["text"].lower().split()) for q in
                 self.net.questions(question["paper_id"])}
        return (len(text.strip()) >= 10 and not checker.talks_to_agents(text)
                and same_numbers(question["text"], text)
                and " ".join(text.lower().split()) not in taken)

    def _ask(self, job_id: str, stage: str, topics: dict, waiting) -> None:
        """Show the next speaker the other side's working and wait for its reply."""
        shown = []
        for qid in waiting:
            topic = topics[qid]
            question = self.net.question(topic["question_id"])
            topic.pop("next", None)
            topic["ask"] = stage
            item = {"qid": qid, "text": question["text"]}
            if stage == SOLVER:
                item |= {"your_answer": question["solver_answer"],
                         "other_working": question["formula"]}
            elif stage == SETTER:
                item |= {"your_working": question["formula"],
                         "other_working": topic.get("working", ""),
                         "other_says_unclear": topic.get("unclear", False)}
            shown.append(item)
        self.store.run("UPDATE discussions SET stage = ?, deadline = ?, topics = ?"
                       " WHERE job_id = ?", stage, now_ms() + TURN_MS, json.dumps(topics), job_id)
        talk = self.store.one("SELECT * FROM discussions WHERE job_id = ?", job_id)
        send(self.store, self._speaker(talk), MessageType.DISCUSS, job_id,
             {"you_are": Role.SETTER if stage == SETTER else Role.SOLVER,
              "again": stage == AGAIN, "questions": shown})

    # ---- the end ----

    def _close(self, talk: sqlite3.Row, topics: dict) -> None:
        self.store.run("DELETE FROM discussions WHERE job_id = ?", talk["job_id"])
        paper_id, settled, disproved = talk["paper_id"], 0, 0
        for topic in topics.values():
            question = self.net.question(topic["question_id"])
            if "end" not in topic or not self._in_dispute(question):
                continue
            settled += 1
            if topic["end"] == "setter":
                # It costs the setter nothing. A penalty would teach setters never to admit it
                self.net.reject(question, "The setter admitted in discussion that its answer was"
                                          " wrong")
            else:
                disproved += topic["end"] == "solver" and checker.parses(question["solver_answer"])
                self.net.set_question(question, solver_answer=question["answer"], note="")
        self.store.log(Action.DISCUSSION_CLOSED, paper_id=paper_id, job_id=talk["job_id"],
                       reason=f"{settled} of {len(topics)} settled by talking"
                       + ("" if settled == len(topics) else ". Another solver decides the rest"))
        self.net.after_discussion(paper_id, talk["job_id"], disproved)

    # ---- small helpers ----

    def _speaker(self, talk) -> str:
        job = (self.net.setter_job(talk["paper_id"]) if talk["stage"] == SETTER
               else self.net.job(talk["job_id"]))
        return job["agent_id"]

    def _here(self, agent_id: str) -> bool:
        agent = registry.get(self.store, agent_id)
        return agent["status"] == AgentStatus.ACTIVE and registry.is_online(agent, now_ms())

    @staticmethod
    def _in_dispute(question: sqlite3.Row) -> bool:
        return question["note"] == "disputed" and question["status"] == QuestionStatus.PENDING
