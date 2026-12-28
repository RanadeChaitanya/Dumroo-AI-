"""What an owner can do over HTTP. They see their own agents and nothing else."""
import json
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request
from pydantic import Field

from invigilator import dashboard
from invigilator.accounts import Accounts, Limit
from invigilator.contracts import CardClaim, ShortText, Strict
from invigilator.crypto import agent_id_for
from invigilator.jobs import Network

ACCOUNT_LIMIT = (10, 600)  # new accounts from one address, in seconds


Password = Annotated[str, Field(min_length=1, max_length=128)]


class Proof(Strict):
    """Asked again before anything a thief would want, so a stolen login is not enough."""

    password: Password
    second: Annotated[str, Field(max_length=20)] = ""  # from the authenticator app, if it is on


class Login(Proof):
    name: Annotated[str, Field(min_length=3, max_length=40)]


class Code(Strict):
    code: ShortText


class Approval(Proof):
    code: ShortText


class NewPassword(Proof):
    new_password: Password


def routes(network: Network, accounts: Accounts) -> APIRouter:
    store = network.store
    api = APIRouter(prefix="/api")
    accounts_opened = Limit(*ACCOUNT_LIMIT, "new accounts")

    def token(x_owner_token: Annotated[str, Header()] = "") -> str:
        return x_owner_token

    def owner(given: Annotated[str, Depends(token)]) -> str:
        return accounts.owner(given)

    def watching(given: Annotated[str, Depends(token)]) -> str:
        return accounts.owner(given, active=False)

    Owner, Token = Annotated[str, Depends(owner)], Annotated[str, Depends(token)]

    def address(request: Request) -> str:
        return request.client.host if request.client else ""

    def prove(name: str, body: Proof, request: Request) -> None:
        accounts.prove(name, body.password, body.second, address(request))

    @api.post("/account/sign-up")
    def sign_up(body: Login, request: Request) -> dict[str, str]:
        accounts_opened.check(address(request))
        return {"token": accounts.sign_up(body.name, body.password, address(request))}

    @api.post("/account/sign-in")
    def sign_in(body: Login, request: Request) -> dict[str, str]:
        return {"token": accounts.sign_in(body.name, body.password, body.second,
                                          address(request))}

    @api.post("/me/sign-out")
    def sign_out(_: Owner, given: Annotated[str, Depends(token)]) -> dict[str, bool]:
        accounts.sign_out(given)
        return {"ok": True}

    @api.post("/me/sign-out-others")
    def sign_out_others(name: Owner, given: Token) -> dict[str, int]:
        return {"ended": accounts.end_other_logins(name, given)}

    @api.post("/me/password")
    def password(body: NewPassword, name: Owner, given: Token, request: Request) -> dict[str, bool]:
        prove(name, body, request)
        accounts.change_password(name, body.new_password, given)
        return {"ok": True}

    @api.post("/me/second-step")
    def second_step(body: Proof, name: Owner, request: Request) -> dict[str, str]:
        prove(name, body, request)
        return {"secret": accounts.second.start(name)}

    @api.post("/me/second-step/on")
    def second_step_on(body: Code, name: Owner, given: Token) -> dict[str, list[str]]:
        return {"recovery_codes": accounts.second_step_on(name, body.code, given)}

    @api.post("/me/second-step/off")
    def second_step_off(body: Proof, name: Owner, request: Request) -> dict[str, bool]:
        prove(name, body, request)
        accounts.second_step_off(name)
        return {"ok": True}

    @api.get("/me")
    def me(name: Annotated[str, Depends(watching)]) -> dict:
        rows = store.all("SELECT agent_id FROM agents WHERE owner = ? ORDER BY joined", name)
        return {"name": name, "safety": accounts.safety(name),
                "agents": [dashboard.agent(store, r["agent_id"]) for r in rows]}

    @api.post("/me/waiting")
    def waiting(body: Code, _: Owner) -> dict:
        """The card behind a code, so its owner can see what they are about to approve."""
        row = accounts.waiting(body.code)
        return {"code": row["code"], "agent_id": agent_id_for(row["public_key"]),
                "claim": CardClaim(**json.loads(row["claim"]))}

    @api.post("/me/approve")
    def approve(body: Approval, name: Owner, request: Request) -> dict[str, str]:
        prove(name, body, request)
        return {"agent_id": accounts.approve(name, body.code)}

    @api.post("/me/agents/{agent_id}/pause")
    def pause(agent_id: str, name: Owner) -> dict[str, bool]:
        accounts.pause(name, agent_id)
        network.tick()  # hand its work to someone else now
        return {"ok": True}

    @api.post("/me/agents/{agent_id}/resume")
    def resume(agent_id: str, name: Owner) -> dict[str, bool]:
        accounts.resume(name, agent_id)
        return {"ok": True}

    @api.post("/me/agents/{agent_id}/new-key")
    def new_key(agent_id: str, body: Proof, name: Owner, request: Request) -> dict[str, str]:
        prove(name, body, request)
        return {"code": accounts.new_key(name, agent_id)}

    @api.post("/me/agents/{agent_id}/audition")
    def audition(agent_id: str, name: Owner) -> dict[str, str]:
        accounts.mine(name, agent_id)
        return {"job_id": network.auditions.start(agent_id)}

    return api
