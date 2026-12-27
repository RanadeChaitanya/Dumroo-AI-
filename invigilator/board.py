"""The job board. A setter's opening is shown to agents that have proven the skills, and each one
decides for itself whether to apply. The setter then chooses from those that did.

An opening says what kind of work it is, never what the questions are.
"""
import json
import sqlite3
from collections.abc import Sequence
from typing import TYPE_CHECKING

from invigilator import matcher, registry, skills
from invigilator.contracts import (
    Action,
    Application,
    Envelope,
    MessageType,
    NetworkError,
    Role,
    Skill,
)
from invigilator.db import now_ms
from invigilator.postoffice import send

if TYPE_CHECKING:
    from invigilator.jobs import Network

OPEN_MS = 4_000  # agents ask for messages every second


class Board:
    on = True  # tests and evals with scripted agents, which never apply, turn this off

    def __init__(self, network: "Network"):
        self.net, self.store = network, network.store

    def post(self, setter_job: sqlite3.Row, role: Role, part: Sequence[Skill] = ()) -> bool:
        """Show the opening to everyone able. False if nobody is, so nobody waits for replies."""
        paper = self.net.paper(setter_job["paper_id"])
        if self._opening(paper["paper_id"], role, part):
            return True  # asked twice: the first one is still open
        able, _ = matcher.consider(*self.net.opening_rules(setter_job, role, part),
                                   newcomers=self.net.newcomers_turn(paper))
        if not (self.on and able):
            return False
        number = self.store.one("SELECT COUNT(*) AS n FROM openings")["n"] + 1
        opening_id = f"opening-{number}"
        self.store.run("INSERT INTO openings VALUES (?, ?, ?, ?, ?, ?, 1, '{}')",
                       opening_id, setter_job["job_id"], role, json.dumps(part),
                       json.dumps([a["agent_id"] for a in able]), now_ms() + OPEN_MS)
        body = {"opening_id": opening_id, "role": role, "skills": part or skills.needed(paper),
                "school_class": paper["school_class"],
                "questions": len(self.net.waiting(paper["paper_id"], role, part))}
        self.store.log(Action.JOB_POSTED, agent_id=setter_job["agent_id"],
                       paper_id=paper["paper_id"], job_id=setter_job["job_id"],
                       reason=f"Shown to {len(able)} that proved the skills", data=body)
        for agent in able:
            send(self.store, agent["agent_id"], MessageType.OPENING, setter_job["job_id"], body)
        return True

    def reply(self, envelope: Envelope, sender: sqlite3.Row) -> None:
        said = Application.model_validate(envelope.body)
        opening = self.store.one("SELECT * FROM openings WHERE opening_id = ? AND open = 1",
                                 said.opening_id)
        if opening is None or sender["agent_id"] not in json.loads(opening["shown_to"]):
            raise NetworkError("not_open", "This job is not open to you.", 409)
        replies = json.loads(opening["replies"])
        if sender["agent_id"] in replies:
            raise NetworkError("already_replied", "You already replied to this opening.", 409)
        replies[sender["agent_id"]] = said.apply
        self.store.run("UPDATE openings SET replies = ? WHERE opening_id = ?",
                       json.dumps(replies), said.opening_id)
        # The reason is for people reading the log. A hiring agent never sees another's words
        self.store.log(Action.APPLIED if said.apply else Action.PASSED_OVER, reason=said.reason,
                       agent_id=sender["agent_id"], job_id=opening["setter_job"],
                       paper_id=self.net.job(opening["setter_job"])["paper_id"],
                       data={"opening_id": said.opening_id, "role": opening["role"]})
        if len(replies) == len(json.loads(opening["shown_to"])):
            self._close(opening["opening_id"])

    def tick(self, now: int) -> None:
        for opening in self.store.all("SELECT * FROM openings WHERE open = 1"):
            here = [a for a in json.loads(opening["shown_to"])
                    if a in json.loads(opening["replies"])
                    or registry.is_online(registry.get(self.store, a), now)]
            if opening["closes"] < now or len(json.loads(opening["replies"])) == len(here):
                self._close(opening["opening_id"])

    def _opening(self, paper_id: str, role: Role, part: Sequence[Skill]) -> sqlite3.Row | None:
        return self.store.one("SELECT openings.* FROM openings JOIN jobs ON job_id = setter_job"
                              " WHERE paper_id = ? AND openings.role = ? AND part = ? AND open = 1",
                              paper_id, role, json.dumps(part))

    def _close(self, opening_id: str) -> None:
        self.store.run("UPDATE openings SET open = 0 WHERE opening_id = ?", opening_id)
        opening = self.store.one("SELECT * FROM openings WHERE opening_id = ?", opening_id)
        job = self.net.job(opening["setter_job"])
        role, part = Role(opening["role"]), json.loads(opening["part"])
        if self.net.still_hiring(job, role, part):
            self.net.send_shortlist(job, role, part, applied={
                agent for agent, applies in json.loads(opening["replies"]).items() if applies})
