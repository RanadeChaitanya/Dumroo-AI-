"""HTTP routes. Decisions live in the other modules."""
import json
import logging
import secrets
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field

from invigilator import brief, dashboard, detect, postoffice, registry
from invigilator.accounts import Accounts, Limit
from invigilator.attack_runner import AttackRunner
from invigilator.contracts import (
    Action,
    CardClaim,
    Envelope,
    MessageType,
    NetworkError,
    PaperRequest,
    ShortText,
    Strict,
)
from invigilator.db import Store, now_ms
from invigilator.jobs import Network
from invigilator.owner_routes import routes as owner_routes
from invigilator.receipts import Receipts
from invigilator.views import AttackReport, EvalResult, LogView, StateView

ROOT = Path(__file__).resolve().parent.parent
MAX_REQUEST_BYTES = 100_000
TICK_SECONDS = 1.0
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


class JoinRequest(Strict):
    public_key: ShortText
    invite: Annotated[str, Field(max_length=80)] = ""  # none: wait for an owner's approval
    claim: CardClaim


class JoinProof(Strict):
    challenge_id: ShortText
    signature: Annotated[str, Field(max_length=128)]


class WaitingCode(Strict):
    code: ShortText


JOIN_LIMIT = (20, 600)  # agents without an invite from one address, in seconds
FORGED_LIMIT = (60, 60)  # false messages from one address that are looked into and logged


class Reason(Strict):
    reason: Annotated[str, Field(min_length=1, max_length=300)]


class InviteRequest(Strict):
    owner: ShortText
    uses: Annotated[int, Field(ge=1, le=200)] = 1


def create_app(store: Store, *, mode: str, demo: bool, operator_token: str) -> FastAPI:
    network = Network(store, mode=mode)
    runner = AttackRunner(mode, operator_token)
    receipts, accounts = Receipts(store), Accounts(store)
    joining = Limit(*JOIN_LIMIT, "agents joining")
    forged = Limit(*FORGED_LIMIT, "messages with a wrong signature")

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        done = threading.Event()

        def keep_time() -> None:
            while not done.wait(TICK_SECONDS):
                try:
                    network.tick()
                    network.auditions.tick()
                except Exception:  # one bad tick must not end all deadlines
                    logging.exception("Could not check deadlines")

        clock = threading.Thread(target=keep_time, daemon=True)
        clock.start()
        yield
        runner.stop()
        done.set()
        clock.join()

    app = FastAPI(title="Invigilator", lifespan=lifespan, docs_url=None, redoc_url=None,
                  openapi_url=None)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        length = request.headers.get("content-length", "0")
        if request.method == "POST" and not (
                length.isdigit() and int(length) <= MAX_REQUEST_BYTES
                and "transfer-encoding" not in request.headers):
            return _error("too_large", "The request is too large.", 413)
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        return response

    @app.exception_handler(NetworkError)
    async def refused(_: Request, error: NetworkError) -> JSONResponse:
        return _error(error.code, error.message, error.status)

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, error: RequestValidationError) -> JSONResponse:
        where = ".".join(str(part) for part in error.errors()[0]["loc"])
        return _error("bad_request", f"The request is not valid (see {where}).", 422)

    # ---- for agents: every message is signed ----

    @app.post("/api/join")
    def join(body: JoinRequest, request: Request) -> dict[str, str]:
        if not body.invite:
            joining.check(request.client.host if request.client else "")
        return registry.begin_join(store, body.public_key, body.invite, body.claim)

    @app.post("/api/join/confirm")
    def confirm(body: JoinProof) -> dict[str, str]:
        joined = registry.confirm_join(store, body.challenge_id, body.signature)
        if not joined.startswith("agent-"):
            return {"code": joined, "receipt_key": receipts.public_key}
        agent_id = joined
        if demo:
            from invigilator import seed
            seed.add_history(store, agent_id)
        return {"agent_id": agent_id, "receipt_key": receipts.public_key}

    @app.post("/api/join/waiting")
    def still_waiting(body: WaitingCode) -> dict[str, bool]:
        """False once the code was approved or has expired. The agent's next poll says which."""
        return {"waiting": store.one("SELECT 1 FROM waiting WHERE code = ? AND expires >= ?",
                                     body.code, now_ms()) is not None}

    def receive(envelope: Envelope, request: Request):
        address = request.client.host if request.client else ""
        try:
            return postoffice.receive(store, envelope, quiet=forged.over(address))
        except NetworkError as error:
            if error.code in postoffice.UNPROVEN:
                forged.add(address)
            raise

    @app.post("/api/messages")
    def message(envelope: Envelope, request: Request) -> dict[str, bool]:
        sender = receive(envelope, request)
        if envelope.type == MessageType.POLL:
            raise NetworkError("wrong_route", "Send POLL to /api/inbox.")
        try:
            network.handle(envelope, sender)
        except NetworkError as error:
            store.log(Action.MESSAGE_BLOCKED, agent_id=envelope.sender, reason=error.message,
                      data={"code": error.code, "type": envelope.type})
            raise
        return {"ok": True}

    @app.post("/api/inbox")
    def inbox(envelope: Envelope, request: Request) -> dict:
        if envelope.type != MessageType.POLL:
            raise NetworkError("wrong_route", "Only POLL belongs here.")
        receive(envelope, request)
        if new_key := envelope.body.get("new_key"):
            registry.roll_key(store, envelope.sender, str(new_key),
                              str(envelope.body.get("proof", "")))
        log_now = receipts.check(envelope.sender, envelope.body.get("receipt"))
        return receipts.sign_reply(envelope.sender, envelope.nonce, {
            "messages": postoffice.collect(store, envelope.sender),
            "receipt": receipts.issue(), "log_now": log_now})

    # ---- for the operator: reads need the token too, because they reveal answers ----

    def operator(request: Request, x_operator_token: Annotated[str, Header()] = "") -> None:
        if request.url.scheme == "https":  # the address shared with other computers
            raise NetworkError("local_only", "Run the network from its own computer.", 403)
        if not secrets.compare_digest(x_operator_token.encode(), operator_token.encode()):
            raise NetworkError("not_operator", "The operator token is missing or wrong.", 401)

    desk = APIRouter(prefix="/api", dependencies=[Depends(operator)])

    @desk.get("/state")
    def state(after: int = 0, paper: str = "") -> StateView:
        view = dashboard.state(store, mode, after, paper)
        view.attack = runner.state()
        view.demo_paper, view.demo_started = runner.demo_paper, runner.demo_started
        return view

    @desk.post("/brief")
    def write_brief(body: brief.PromptText) -> brief.Brief:
        return brief.write(body.prompt, mode)

    @desk.post("/papers")
    def request_paper(body: PaperRequest) -> dict[str, str]:
        return {"paper_id": network.request_paper(body)}

    @desk.post("/papers/{paper_id}/spot-check")
    def spot_check(paper_id: str) -> dict[str, str]:
        return {"job_id": network.recall.spot_check(paper_id)}

    @desk.post("/invites")
    def invite(body: InviteRequest) -> dict[str, str]:
        return {"code": registry.create_invite(store, body.owner, body.uses)}

    @desk.get("/agents/{agent_id}")
    def agent(agent_id: str) -> dict:
        return dashboard.agent(store, agent_id)

    @desk.post("/agents/{agent_id}/stop")
    def stop_agent(agent_id: str, body: Reason) -> dict[str, bool]:
        registry.stop(store, agent_id, body.reason)
        network.tick()  # hand its work to someone else now
        return {"ok": True}

    @desk.post("/agents/{agent_id}/resume")
    def resume_agent(agent_id: str, body: Reason) -> dict[str, bool]:
        registry.resume(store, agent_id, body.reason)
        return {"ok": True}

    @desk.post("/agents/{agent_id}/audition")
    def audition(agent_id: str) -> dict[str, str]:
        return {"job_id": network.auditions.start(agent_id)}

    @desk.post("/stop")
    def stop_all(body: Reason) -> dict[str, bool]:
        with store.tx():
            store.set_setting("paused", "1")
            store.log(Action.NETWORK_STOPPED, reason=body.reason)
        return {"ok": True}

    @desk.post("/resume")
    def resume_all(body: Reason) -> dict[str, bool]:
        with store.tx():
            network.give_more_time()
            store.set_setting("paused", "0")
            store.log(Action.NETWORK_RESUMED, reason=body.reason)
        return {"ok": True}

    @desk.get("/questions/{question_id}/trace")
    def trace(question_id: str) -> dict:
        return dashboard.trace(store, question_id)

    @desk.get("/attacks")
    def attacks() -> list[AttackReport]:
        rows = store.all("SELECT value FROM settings WHERE key LIKE 'attack:%' ORDER BY key")
        return [AttackReport.model_validate_json(row["value"]) for row in rows]

    @desk.post("/attack-reports")
    def save_report(body: AttackReport) -> dict[str, bool]:
        store.set_setting(f"attack:{body.name}", body.model_dump_json())
        return {"ok": True}

    @desk.post("/attacks/{name}")
    def start_attack(name: str, request: Request) -> dict[str, bool]:
        runner.start(name, str(request.base_url).rstrip("/"))
        return {"ok": True}

    @desk.get("/log")
    def log(after: int = 0, after_call: int = 0) -> LogView:
        return dashboard.log(store, after, after_call)

    @desk.get("/log-check")
    def log_check() -> dict:
        first_bad, newest = store.check_log()
        count = store.one("SELECT COUNT(*) AS n FROM events")["n"]
        return {"events": count, "first_bad": first_bad, "newest": newest,
                "holders": receipts.holders}

    @desk.get("/alerts")
    def alerts(since: int = 0) -> list[detect.Alert]:
        return detect.alerts(store, since)

    @desk.get("/evals")
    def evals() -> list[EvalResult]:
        return [EvalResult(**json.loads(path.read_text(encoding="utf-8")))
                for path in sorted((ROOT / "evals" / "results").glob("*.json"))]

    app.include_router(desk)
    app.include_router(owner_routes(network, accounts))
    app.mount("/", StaticFiles(directory=ROOT / "web", html=True))
    return app


def _error(code: str, message: str, status: int) -> JSONResponse:
    return JSONResponse({"code": code, "message": message}, status_code=status)
