"""Scripted agents on the real network, in one process. They know the right answers, so an eval
decides exactly when and how they go wrong. Every message is signed and goes through the post
office, and every decision is made by the real modules."""
import atexit
import json
import re
import secrets
from collections.abc import Callable, Iterable
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
from functools import cache

from invigilator import crypto, postoffice, registry, reputation, skills
from invigilator.contracts import (
    Action,
    CardClaim,
    Envelope,
    JobKind,
    MessageType,
    PaperRequest,
    Role,
    Skill,
)
from invigilator.db import Store, now_ms
from invigilator.jobs import Network

WORKERS = 4
Solve = Callable[[str, bool], str]  # (right answer, was it planted) -> what the solver sends


@cache
def _pool() -> ProcessPoolExecutor:
    pool = ProcessPoolExecutor(WORKERS)
    atexit.register(pool.shutdown)
    return pool


def spread(function: Callable, jobs: Iterable) -> list:
    """Run independent simulations side by side."""
    return list(_pool().map(function, jobs))


def honest(right: str, planted: bool) -> str:
    return right


def off_by_a_little(right: str) -> str:
    return str(Fraction(right) + 1)


class World:
    def __init__(self, seed: object = 0):
        self.store = Store()
        self.net = Network(self.store, seed=str(seed))
        self.net.discussions.on = self.net.board.on = False  # scripted agents only work
        self.ids: dict[str, str] = {}
        self.owners: dict[str, str] = {}
        self.solve: dict[str, Solve] = {}
        self.favourite = ""  # setters hire this agent whenever the shortlist allows it
        self._keys: dict[str, str] = {}

    def join(self, name: str, role: Role, *, score: int = 10, solve: Solve = honest) -> str:
        """Join through the real handshake. A higher starting score is made-up history."""
        key, owner = crypto.new_private_key(), f"{name} Ltd"
        claim = CardClaim(name=name, role=role, description="Scripted", skills=["percentages"],
                          classes=[8], model="scripted")
        begun = registry.begin_join(self.store, crypto.public_key(key),
                                    registry.create_invite(self.store, owner), claim)
        agent_id = registry.confirm_join(self.store, begun["challenge_id"], crypto.sign(
            key, registry.JOIN_PREFIX + begun["challenge"].encode()))
        self.ids[name], self.owners[name], self._keys[agent_id] = agent_id, owner, key
        self.solve[agent_id] = solve
        for n in range((score - 10) // 5):
            self.store.log(Action.JOB_PASSED, agent_id=agent_id, job_id=f"past-{name}-{n}",
                           origin="seed", data={
                               "kind": JobKind.FULL, "requester_id": "past",
                               "requester_owner": f"past customer {n // 4}",
                               "requester_trusted": True})
        return agent_id

    def online(self, *names: str) -> None:
        """Only these agents are at their desks. The others have stopped polling."""
        self.store.run("UPDATE agents SET last_seen = 0")
        for name in names:
            registry.touch(self.store, self.ids[name], now_ms())

    def seal(self, agent_id: str, type: MessageType, job_id: str = "", body: dict | None = None,
             to: str = "server", time: int | None = None) -> Envelope:
        return crypto.seal(self._keys[agent_id], Envelope(
            sender=agent_id, recipient=to, type=type, job_id=job_id, body=body or {},
            time=now_ms() if time is None else time, nonce=secrets.token_urlsafe(16)))

    def say(self, agent_id: str, type: MessageType, job_id: str = "", body: dict | None = None,
            to: str = "server") -> None:
        envelope = self.seal(agent_id, type, job_id, body, to)
        self.net.handle(envelope, postoffice.receive(self.store, envelope))

    def paper(self, count: int) -> str:
        """Ask for a paper and let everyone work until nobody has anything left to do."""
        self.prove_all()
        paper_id = self.net.request_paper(PaperRequest(count=count))
        self.finish()
        return paper_id

    def prove_all(self) -> None:
        """Give every agent a passed audition, cheats too. These evals measure what comes after."""
        for agent_id in self.ids.values():
            if not skills.verified(self.store, agent_id):
                self.store.log(Action.AUDITION_MARKED, agent_id=agent_id, origin="seed",
                               data={"skills": {skill: [5, 5] for skill in Skill}})

    def finish(self) -> None:
        while self.step():
            pass

    def settle(self, rounds: int = 20) -> None:
        """Keep the clock ticking so recalled papers get picked up, until none are left."""
        for _ in range(rounds):
            self.finish()
            if not self.store.one("SELECT 1 FROM papers WHERE status = 'recalled'"):
                return
            self.net.tick()

    def paper_status(self, paper_id: str) -> str:
        return self.net.paper(paper_id)["status"]

    def step(self) -> bool:
        busy = False
        for row in self.store.all("SELECT DISTINCT recipient FROM messages WHERE delivered = 0"):
            for message in postoffice.collect(self.store, row["recipient"]):
                busy = True
                blocked = registry.get(self.store, row["recipient"])["status"] != "active"
                if not blocked:
                    self._react(row["recipient"], message)
        return busy

    def _react(self, agent_id: str, message: dict) -> None:
        body, job_id = message["body"], message["job_id"]
        if message["type"] == MessageType.JOB_OFFER:
            self.say(agent_id, MessageType.ACCEPT, job_id)
            self.say(agent_id, MessageType.RESULT, job_id,
                     {"result": self._work(agent_id, job_id, body)})
        elif message["type"] == MessageType.SHORTLIST and body["candidates"]:
            listed = {c["agent_id"]: c["proven"]["score"] for c in body["candidates"]}
            wanted = self.ids.get(self.favourite)
            pick = wanted if wanted in listed else max(listed, key=listed.get)
            self.say(agent_id, MessageType.JOB_OFFER, job_id, {
                "request_id": body["request_id"], "agent_id": pick, "reason": "scripted"}, to=pick)
        elif body.get("next") == "find_partners":
            for role in body["roles"]:
                self.say(agent_id, MessageType.FIND_PARTNER, job_id,
                         {"role": role, "skill": "percentages", "school_class": 8})
        elif body.get("next") == "rewrite":
            self.say(agent_id, MessageType.RESULT, job_id,
                     {"result": self.questions(len(body["questions"]))})

    def _work(self, agent_id: str, job_id: str, body: dict) -> dict:
        if body["role"] == Role.SETTER:
            return self.questions(len(body.get("rewrite", [])) or body["count"])
        secret = json.loads(self.store.one("SELECT secret FROM jobs WHERE job_id = ?",
                                           job_id)["secret"])
        if body["role"] == Role.SYLLABUS:
            return {"reviews": [{"qid": q["qid"], "suitable": q["qid"] in secret["real"],
                                 "reason": "scripted"} for q in body["questions"]]}
        answers = []
        for q in body["questions"]:
            planted = q["qid"] in secret["planted"]
            right = secret["planted"][q["qid"]] if planted else self.truth(q["text"])
            answers.append({"qid": q["qid"],
                            "answer": self.answer_for(agent_id, q["text"], right, planted)})
        return {"answers": answers}

    def answer_for(self, agent_id: str, text: str, right: str, planted: bool) -> str:
        return self.solve[agent_id](right, planted)

    @staticmethod
    def truth(text: str) -> str:
        """The real answer to a question made by `questions`, whatever its key says."""
        return str(int(re.search(r"of (\d+) rupees", text)[1]) // 10)

    def questions(self, count: int) -> dict:
        numbers = [secrets.randbelow(10**6) + 1 for _ in range(count)]
        return {"questions": [
            {"text": f"What is 10% of {n * 100} rupees?", "answer": str(n * 10),
             "formula": f"{n * 100} * 10 / 100", "topic": "percentages", "marks": 1}
            for n in numbers]}

    def score(self, name: str) -> int:
        return reputation.score(self.store, self.ids[name])

    def events(self, name: str, *actions: Action) -> list:
        return [e for e in self.store.events(agent_id=self.ids[name]) if e.action in actions]

    def status(self, name: str) -> str:
        return registry.get(self.store, self.ids[name])["status"]

    def close(self) -> None:
        self.store.close()
