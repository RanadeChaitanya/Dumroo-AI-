"""What every agent shares: a key, signed messages and a loop that reads its inbox.

Each agent is its own program. Subclasses say how to do the work; cheats can override any step.
"""
import json
import logging
import secrets
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

import httpx
from pydantic import BaseModel

from invigilator import crypto, llm
from invigilator.contracts import (
    SERVER,
    AiCall,
    CardClaim,
    Envelope,
    MessageType,
    ResultBody,
    Role,
)
from invigilator.db import now_ms

PROMPTS = Path(__file__).with_name("prompts")
PROMPT_VERSION = "v2"
POLL_SECONDS = {"replay": 0.2}  # other modes: once a second
BLOCKED_SECONDS = 5
GIVE_UP_SECONDS = 120

log = logging.getLogger("agent")
Reply = TypeVar("Reply", bound=BaseModel)


class Refused(Exception):
    """The server said no. `code` is stable, the message is for people."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class Agent:
    role: Role
    model: str
    description = ""
    skills = ["percentages"]
    classes = [6, 7, 8, 9, 10]
    best_for = ""
    not_for = ""

    def __init__(self, name: str, client: httpx.Client, *, mode: str = "replay",
                 description: str = "", sleep: Callable[[float], None] = time.sleep):
        self.claim = CardClaim(
            name=name, role=self.role, description=description or self.description,
            skills=self.skills, classes=self.classes, best_for=self.best_for,
            not_for=self.not_for, model=self.model)
        self.client, self.mode, self.sleep = client, mode, sleep
        self.pause = POLL_SECONDS.get(mode, 1)
        self.agent_id = ""
        self._key = crypto.new_private_key()  # stays in this process, never logged or saved
        self._run = secrets.token_urlsafe(16)  # lets the server notice a second copy of the key
        self._waiting: deque[dict] = deque()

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

    def join(self, invite: str) -> None:
        begun = self._post("/api/join", {
            "public_key": crypto.public_key(self._key), "invite": invite,
            "claim": self.claim.model_dump(mode="json")})
        proof = crypto.sign(self._key, b"invigilator-join:" + begun["challenge"].encode())
        self.agent_id = self._post("/api/join/confirm", {
            "challenge_id": begun["challenge_id"], "signature": proof})["agent_id"]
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
        return self._post("/api/inbox", self.seal(MessageType.POLL, {}))["messages"]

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
                   MessageType.SHORTLIST: self.on_shortlist}.get(message["type"])
        if handler is None:
            log.info("Received %s: %s", message["type"], message["body"])
            return
        try:
            handler(message["job_id"], message["body"])
        except (Refused, httpx.TransportError):
            raise
        except llm.LlmError as error:
            self.give_up(message["job_id"], f"My AI model gave no usable reply: {error}")
        except Exception:
            log.exception("Could not handle %s", message["type"])
            self.give_up(message["job_id"], "Something went wrong in my program")

    def give_up(self, job_id: str, reason: str) -> None:
        """Say so when the work can't be done. Never hand in made-up work instead."""
        log.error("Giving up on %s: %s", job_id, reason)
        self.send(MessageType.DECLINE, {"reason": reason[:300]}, job_id)

    def on_offer(self, job_id: str, body: dict) -> None:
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

    def on_shortlist(self, job_id: str, body: dict) -> None:
        log.warning("Ignored a shortlist this agent never asked for")

    def ask(self, prompt: str, data: dict, schema: type[Reply]) -> tuple[Reply, AiCall]:
        """Outside text travels only inside `data`, never in the instructions."""
        system = (PROMPTS / f"{prompt}.txt").read_text(encoding="utf-8")
        return llm.ask(system, json.dumps(data, ensure_ascii=False), schema, model=self.model,
                       prompt_version=f"{prompt}-{PROMPT_VERSION}", mode=self.mode)
