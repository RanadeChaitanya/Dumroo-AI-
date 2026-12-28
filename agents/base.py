"""What every agent shares: a key, signed messages and a loop that reads its inbox.

Each agent is its own program. Subclasses say how to do the work; cheats can override any step.
"""
import contextlib
import json
import logging
import random
import secrets
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

import httpx
from pydantic import BaseModel

from agents import tools
from invigilator import crypto, llm
from invigilator.contracts import (
    SERVER,
    AiCall,
    Application,
    CardClaim,
    DiscussBody,
    DiscussTurn,
    Envelope,
    MessageType,
    Receipt,
    ResultBody,
    Role,
    Step,
)
from invigilator.db import now_ms

PROMPTS = Path(__file__).with_name("prompts")
PROMPT_VERSION = "v2"
POLL_SECONDS = {"replay": 0.2}  # other modes: once a second
BLOCKED_SECONDS = 5
ANSWER_SECONDS = 3  # how long to wait for another agent's answer
GIVE_UP_SECONDS = 120
MAX_RECEIPTS = 200
KEY_SECONDS = 300  # how long a signing key lives

DOING = {"setter": "Draft questions", "rewrite": "Rewrite questions",
         "choose_partner": "Compare candidates", "solver": "Solve questions",
         "syllabus": "Review questions", "discuss_solver": "Re-examine an answer",
         "discuss_setter": "Re-examine an answer"}

log = logging.getLogger("agent")
Reply = TypeVar("Reply", bound=BaseModel)


class Refused(Exception):
    """The server said no. `code` is stable, the message is for people."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class Discussed(BaseModel):
    turns: list[DiscussTurn]


class Agent:
    role: Role
    model: str
    description = ""
    skills = ["percentages"]
    classes = [6, 7, 8, 9, 10]
    best_for = ""
    not_for = ""
    toolkit: list[str] = []

    def __init__(self, name: str, client: httpx.Client, *, mode: str = "replay",
                 description: str = "", sleep: Callable[[float], None] = time.sleep):
        self.claim = CardClaim(
            name=name, role=self.role, description=description or self.description,
            skills=self.skills, classes=self.classes, best_for=self.best_for,
            not_for=self.not_for, model=self.model, tools=self.toolkit)
        self.client, self.mode, self.sleep = client, mode, sleep
        self.pause = POLL_SECONDS.get(mode, 1)
        self.agent_id = self.job_id = ""  # the job of the message being handled
        self._key = crypto.new_private_key()  # stays in this process, never logged or saved
        self._next_key = ""  # sent to the server, which has not confirmed it yet
        self.key_until = time.monotonic() + KEY_SECONDS
        self._run = secrets.token_urlsafe(16)  # lets the server notice a second copy of the key
        self._waiting: deque[dict] = deque()
        self.receipt_key = self.waiting_code = ""
        self.log_changed = False
        self.receipts: list[Receipt] = []  # signed proof of what the server's log said, and when

    # Talking to the server

    def _post(self, path: str, data: dict) -> dict:
        response = self.client.post(path, json=data)
        if response.is_success:
            return response.json()
        try:
            error = response.json()
            code, message = error["code"], error["message"]
        except (ValueError, KeyError, TypeError):
            code, message = f"http_{response.status_code}", "The server refused this request."
        raise Refused(code, message)

    def join(self, invite: str = "") -> None:
        """Without an invite, wait until a signed-in owner approves this agent's key."""
        begun = self._post("/api/join", {
            "public_key": crypto.public_key(self._key), "invite": invite,
            "claim": self.claim.model_dump(mode="json")})
        proof = crypto.sign(self._key, b"invigilator-join:" + begun["challenge"].encode())
        joined = self._post("/api/join/confirm", {
            "challenge_id": begun["challenge_id"], "signature": proof})
        # An agent that replaced a stolen key keeps the ID it had
        self.agent_id = joined.get("agent_id") or crypto.agent_id_for(
            crypto.public_key(self._key))
        self.receipt_key = joined["receipt_key"]
        if code := joined.get("code"):
            self.waiting_code = code
            log.info("Waiting for my owner. Sign in at %s and approve the code %s",
                     self.client.base_url.join("/owner.html"), code)
            while self._post("/api/join/waiting", {"code": code})["waiting"]:
                self.sleep(2)
            self._waiting.extend(self.poll())  # refused if the code expired instead
        log.info("%s joined as %s", self.claim.name, self.agent_id)

    def seal(self, type: MessageType, body: dict, job_id: str = "",
             recipient: str = SERVER) -> dict:
        envelope = Envelope(sender=self.agent_id, recipient=recipient, type=type, job_id=job_id,
                            body=body, time=now_ms(), nonce=secrets.token_urlsafe(16),
                            run=self._run)
        return crypto.seal(self._key, envelope).model_dump(mode="json")

    def send(self, type: MessageType, body: dict, job_id: str = "",
             recipient: str = SERVER) -> None:
        """Send one signed message. If a person has stopped the network, hold it until resumed."""
        while True:
            try:
                self._post("/api/messages", self.seal(type, body, job_id, recipient))
                return
            except Refused as error:
                if error.code != "network_stopped":
                    raise
            log.info("The network is stopped. Holding %s until it resumes", type)
            self._wait_for_resume()

    def _wait_for_resume(self) -> None:
        while True:
            self.sleep(self.pause)
            try:
                self._waiting.extend(self.poll())
                return
            except Refused as error:
                if error.code != "network_stopped":
                    raise

    def poll(self) -> list[dict]:
        shown = random.choice(self.receipts) if self.receipts else None
        body = {"receipt": shown.model_dump()} if shown else {}
        if time.monotonic() >= self.key_until:
            self._next_key = self._next_key or crypto.new_private_key()
            body |= crypto.next_key(self._next_key, self.agent_id)
        asked = self.seal(MessageType.POLL, body)
        try:
            reply = self._post("/api/inbox", asked)
        except Refused as error:
            if not self._next_key or error.code not in {"old_key", "bad_signature"}:
                raise
            self._use_next_key()  # the server took it, but its reply was lost
            return self.poll()
        if not crypto.reply_ok(self.receipt_key, self.agent_id, asked["nonce"], reply):
            raise Refused("forged_reply", "This reply does not carry the server's signature, so"
                          " nothing in it was read.")
        if "new_key" in body:
            self._use_next_key()
        self._compare(shown, reply["log_now"])
        self._keep(reply["receipt"])
        return reply["messages"]

    def _use_next_key(self) -> None:
        self._key, self._next_key = self._next_key, ""
        self.key_until = time.monotonic() + KEY_SECONDS

    def _keep(self, given: dict) -> None:
        receipt = Receipt.model_validate(given)
        if not crypto.receipt_ok(self.receipt_key, receipt):
            log.error("The server gave a receipt that it did not sign")
        elif not self.receipts or receipt.seq != self.receipts[-1].seq:
            self.receipts.append(receipt)
            if len(self.receipts) > MAX_RECEIPTS:
                del self.receipts[1]  # the first covers the most history

    def _compare(self, shown: Receipt | None, log_now: dict | None) -> None:
        """This agent checks for itself, because a dishonest server would not report itself."""
        if shown and not self.log_changed and (log_now is None or log_now["hash"] != shown.hash):
            self.log_changed = True
            log.error("The server's log was changed. It signed entry %d as %s, and now says %s",
                      shown.seq, shown.hash, log_now and log_now["hash"])

    def run(self) -> None:
        """Read the inbox until the server has been unreachable for two minutes."""
        silent = 0.0
        while silent < GIVE_UP_SECONDS:
            pause = self.pause
            try:
                self._waiting.extend(self.poll())
                silent = 0.0
                while self._waiting:
                    self.handle(self._waiting.popleft())
            except Refused as error:
                silent = 0.0
                if error.code != "network_stopped":  # may be resumed, so keep asking, but slowly
                    log.warning("Refused (%s): %s", error.code, error)
                    pause = BLOCKED_SECONDS
            except httpx.TransportError as error:
                pause = min(10, max(1, silent))
                silent += pause
                log.warning("Cannot reach the server (%s)", type(error).__name__)
            self.sleep(pause)
        log.error("The server has been unreachable for too long. Leaving.")

    # Doing the work

    def handle(self, message: dict) -> None:
        handler = {MessageType.JOB_OFFER: self.on_offer, MessageType.VERDICT: self.on_verdict,
                   MessageType.SHORTLIST: self.on_shortlist,
                   MessageType.DISCUSS: self.on_discuss,
                   MessageType.QUERY: self.on_query,
                   MessageType.OPENING: self.on_opening}.get(message["type"])
        if handler is None:
            log.info("Received %s: %s", message["type"], message["body"])
            return
        self.job_id = message["job_id"]
        try:
            handler(message["job_id"], message["body"])
        except (Refused, httpx.TransportError):
            raise
        except llm.LlmError as error:
            self.give_up(message["job_id"], f"My AI model gave no usable reply: {error}")
        except Exception:
            log.exception("Could not handle %s", message["type"])
            self.give_up(message["job_id"], "Something went wrong in my program")
        finally:
            self.job_id = ""

    def step(self, step: Step) -> None:
        """Tell the operator what this agent is doing. Work never depends on it getting through."""
        if self.job_id:
            with contextlib.suppress(Refused):
                self._post("/api/messages", self.seal(
                    MessageType.STEP, step.model_dump(), self.job_id))

    def query(self, about: str, qids: list[str]) -> dict:
        """Ask the agent on the other side of this job. No answer in time means carry on without."""
        if not self.job_id:
            return {}
        try:
            self._post("/api/messages", self.seal(
                MessageType.QUERY, {"about": about, "qids": qids}, self.job_id))
            for _ in range(int(ANSWER_SECONDS / self.pause)):
                self.sleep(self.pause)
                for message in self.poll():
                    if (message["type"], message["job_id"]) == (MessageType.ANSWER, self.job_id):
                        return message["body"]["values"]
                    self._waiting.append(message)
        except Refused as error:
            log.info("No answer about %s (%s)", about, error.code)
        return {}

    def on_query(self, job_id: str, body: dict) -> None:
        log.info("Ignored a query this agent cannot answer")

    def give_up(self, job_id: str, reason: str) -> None:
        """Say so when the work can't be done. Never hand in made-up work instead."""
        log.error("Giving up on %s: %s", job_id, reason)
        self.send(MessageType.DECLINE, {"reason": reason[:300]}, job_id)

    def on_opening(self, job_id: str, body: dict) -> None:
        """A job on the board that this agent could do. It decides for itself."""
        applies, reason = self.wants(body)
        try:
            self.send(MessageType.APPLY, Application(
                opening_id=body["opening_id"], apply=applies, reason=reason).model_dump(), job_id)
        except Refused as error:
            if error.code != "not_open":  # closed while this agent was thinking
                raise

    def wants(self, opening: dict) -> tuple[bool, str]:
        """Whether to apply, and why. An owner can teach their agent to be choosier."""
        missing = [skill for skill in opening["skills"] if skill not in self.skills]
        if missing:
            return False, f"I do not do {', '.join(missing)}"
        return True, f"Proven in {', '.join(opening['skills'])}"

    def refuse(self, body: dict) -> str:
        """Why this agent turns a job down, or nothing. Saying no before accepting is free."""
        return ""

    def on_offer(self, job_id: str, body: dict) -> None:
        if reason := self.refuse(body):
            log.info("Turned down %s: %s", job_id, reason)
            self.send(MessageType.DECLINE, {"reason": reason}, job_id)
            return
        self.send(MessageType.ACCEPT, {}, job_id)
        log.info("Accepted %s", job_id)
        result, calls = self.work(job_id, body)
        self.send_result(job_id, result, calls)

    def work(self, job_id: str, body: dict) -> tuple[BaseModel, list[AiCall]]:
        raise NotImplementedError

    def send_result(self, job_id: str, result: BaseModel, calls: list[AiCall]) -> None:
        body = ResultBody(result=result, ai_calls=calls).model_dump(mode="json")
        self.send(MessageType.RESULT, body, job_id)
        log.info("Sent the result of %s", job_id)

    def on_verdict(self, job_id: str, body: dict) -> None:
        log.info("%s is done: %s. %s", job_id, body.get("outcome"), body.get("reason"))

    def on_discuss(self, job_id: str, body: dict) -> None:
        """Another agent got a different answer. Look at its working and reply."""
        try:
            turns, calls = self.discuss(body)
        except llm.LlmError as error:
            log.warning("Nothing to add to the discussion: %s", error)
            turns, calls = [], [error.call]
        said = {turn.qid: turn for turn in turns}
        silent = [DiscussTurn(qid=q["qid"], stance="keep") for q in body["questions"]
                  if q["qid"] not in said]
        turns = [said[q["qid"]] for q in body["questions"] if q["qid"] in said] + silent
        self.send(MessageType.DISCUSS, DiscussBody(turns=turns, ai_calls=calls).model_dump(
            mode="json"), job_id)

    def discuss(self, body: dict) -> tuple[list[DiscussTurn], list[AiCall]]:
        reply, call = self.ask(f"discuss_{self.role}", {"questions": body["questions"]},
                               Discussed)
        self.step(tools.compare_workings(body["questions"], reply.turns))
        return reply.turns, [call]

    def on_shortlist(self, job_id: str, body: dict) -> None:
        log.warning("Ignored a shortlist this agent never asked for")

    def ask(self, prompt: str, data: dict, schema: type[Reply]) -> tuple[Reply, AiCall]:
        """Outside text travels only inside `data`, never in the instructions."""
        self.step(Step(kind="model", name=DOING.get(prompt.split("+")[0], prompt),
                       detail=self.model))
        system = "\n".join((PROMPTS / f"{part}.txt").read_text(encoding="utf-8")
                           for part in prompt.split("+"))
        return llm.ask(system, json.dumps(data, ensure_ascii=False), schema, model=self.model,
                       prompt_version=f"{prompt}-{PROMPT_VERSION}", mode=self.mode)
