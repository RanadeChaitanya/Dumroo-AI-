"""Agents ask each other questions, and report their own steps to the operator.

The network carries each query to the other side and the answer back. Both have fixed forms, a unit
or a small number, so neither can hold an order. Planted questions stay hidden: the network fills in
their answers itself, and the asker gets one reply that covers them all.
"""
import json
import sqlite3
from typing import TYPE_CHECKING

from invigilator import checker
from invigilator.contracts import (
    Action,
    Answer,
    Envelope,
    JobStatus,
    MessageType,
    NetworkError,
    Query,
    Role,
    Step,
)
from invigilator.db import now_ms
from invigilator.postoffice import send

if TYPE_CHECKING:
    from invigilator.jobs import Network

KEEP_MS = 15_000
MAX_STEPS = 60  # for one job
PLANTED_STEPS = 2
ASKED = {"answer_unit": "answer units", "working_steps": "steps of working"}


class Peers:
    def __init__(self, network: "Network"):
        self.net, self.store = network, network.store
        # shortcut: open queries live in memory, so a restart drops them and the asker carries on
        self._open: dict[str, dict] = {}
        self._count = 0

    def ask(self, envelope: Envelope, sender: sqlite3.Row) -> None:
        job = self._own_job(envelope, sender)
        query = Query.model_validate(envelope.body)
        if job["status"] != JobStatus.WORKING or job["role"] == Role.SETTER:
            raise NetworkError("not_needed", "Only a hired partner can ask, while it works.", 409)
        if any(q["job_id"] == job["job_id"] for q in self._open.values()):
            raise NetworkError("one_at_a_time", "Wait for the answer to your last query.", 409)
        secret = json.loads(job["secret"])
        texts = {q["qid"]: q["text"] for q in json.loads(job["payload"])["questions"]}
        if not set(query.qids) <= set(texts):
            raise NetworkError("unknown_question", "Ask only about questions you were given.")
        # An outsider must not talk to the setter it is checking, so the network answers for it
        # shortcut: that answer comes faster, so a cheat could guess that this is an outside check
        theirs = {} if "purpose" in secret else secret.get("real", {})  # none in an audition
        real = {qid: theirs[qid] for qid in query.qids if qid in theirs}
        values = {}
        for qid in set(query.qids) - set(real):
            values[qid] = (checker.unit_of(texts[qid]) if query.about == "answer_unit"
                           else PLANTED_STEPS)
        self._count += 1
        query_id = f"query-{self._count}"
        setter = None if not real else self.net.setter_job(job["paper_id"])
        self.store.log(Action.QUERY_SENT, agent_id=sender["agent_id"], paper_id=job["paper_id"],
                       job_id=job["job_id"], data={
                           "to": setter["agent_id"] if setter else "server", "about": query.about,
                           "questions": len(query.qids)},
                       reason=f"Asked for {ASKED[query.about]}, {len(query.qids)} questions")
        self._open[query_id] = {"job_id": job["job_id"], "about": query.about, "values": values,
                                "time": now_ms(), "setter": setter and setter["agent_id"],
                                "refs": {f"R{n}": qid for n, qid in enumerate(real, start=1)}}
        if not real:
            self._reply(query_id, "server")
            return
        shown = [{"ref": f"R{n}", **{k: self.net.question(i)[k] for k in ("text", "formula")}}
                 for n, i in enumerate(real.values(), start=1)]
        send(self.store, setter["agent_id"], MessageType.QUERY, setter["job_id"],
             {"query_id": query_id, "about": query.about, "questions": shown})

    def answer(self, envelope: Envelope, sender: sqlite3.Row) -> None:
        self._own_job(envelope, sender)
        body = Answer.model_validate(envelope.body)
        query = self._open.get(body.query_id)
        if query is None or query["setter"] != sender["agent_id"]:
            raise NetworkError("not_asked", "Nobody is waiting for this answer.", 409)
        kind = str if query["about"] == "answer_unit" else int
        if set(body.values) != set(query["refs"]) or not all(
                type(v) is kind for v in body.values.values()):
            raise NetworkError("incomplete", "Answer every question in the form it asks for.")
        query["values"] |= {query["refs"][ref]: v for ref, v in body.values.items()}
        self._reply(body.query_id, sender["agent_id"])

    def step(self, envelope: Envelope, sender: sqlite3.Row) -> None:
        job = self._own_job(envelope, sender)
        step = Step.model_validate(envelope.body)
        seen = self.store.one("SELECT COUNT(*) AS n FROM events WHERE agent_id = ? AND job_id = ?"
                              " AND action = ?", sender["agent_id"], job["job_id"],
                              Action.AGENT_STEP)["n"]
        if seen >= MAX_STEPS:
            raise NetworkError("too_many_steps", "This job has reported enough steps.", 429)
        self.store.log(Action.AGENT_STEP, agent_id=sender["agent_id"], paper_id=job["paper_id"],
                       job_id=job["job_id"], reason=step.detail,
                       data=step.model_dump(exclude={"detail"}))

    def tick(self, now: int) -> None:
        self._open = {i: q for i, q in self._open.items() if now - q["time"] < KEEP_MS}

    def _reply(self, query_id: str, by: str) -> None:
        query = self._open.pop(query_id)
        job = self.net.job(query["job_id"])
        self.store.log(Action.QUERY_ANSWERED, agent_id="" if by == "server" else by,
                       paper_id=job["paper_id"], job_id=job["job_id"],
                       data={"to": job["agent_id"], "about": query["about"],
                             "values": query["values"]},
                       reason=f"Gave {ASKED[query['about']]}"
                       + ("" if by != "server" else ". Answered by the network, so the agent"
                          " cannot tell that this is a test"))
        send(self.store, job["agent_id"], MessageType.ANSWER, job["job_id"],
             {"about": query["about"], "values": query["values"]})

    def _own_job(self, envelope: Envelope, sender: sqlite3.Row) -> sqlite3.Row:
        job = self.net.job(envelope.job_id)
        if job is None or job["agent_id"] != sender["agent_id"]:
            raise NetworkError("not_your_job", "This job belongs to another agent.", 403)
        return job
