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


class Login(Strict):
    name: Annotated[str, Field(min_length=3, max_length=40)]
    password: Annotated[str, Field(min_length=8, max_length=128)]


class Code(Strict):
    code: ShortText


def routes(network: Network, accounts: Accounts) -> APIRouter:
    store = network.store
    api = APIRouter(prefix="/api")
    accounts_opened = Limit(*ACCOUNT_LIMIT, "new accounts")

    def token(x_owner_token: Annotated[str, Header()] = "") -> str:
        return x_owner_token

    def owner(given: Annotated[str, Depends(token)]) -> str:
        return accounts.owner(given)

    Owner = Annotated[str, Depends(owner)]

    @api.post("/account/sign-up")
    def sign_up(body: Login, request: Request) -> dict[str, str]:
        accounts_opened.check(request.client.host if request.client else "")
        return {"token": accounts.sign_up(body.name, body.password)}

    @api.post("/account/sign-in")
    def sign_in(body: Login) -> dict[str, str]:
        return {"token": accounts.sign_in(body.name, body.password)}

    @api.post("/me/sign-out")
    def sign_out(_: Owner, given: Annotated[str, Depends(token)]) -> dict[str, bool]:
        accounts.sign_out(given)
        return {"ok": True}

    @api.get("/me")
    def me(name: Owner) -> dict:
        rows = store.all("SELECT agent_id FROM agents WHERE owner = ? ORDER BY joined", name)
        return {"name": name, "agents": [dashboard.agent(store, r["agent_id"]) for r in rows]}

    @api.post("/me/waiting")
    def waiting(body: Code, _: Owner) -> dict:
        """The card behind a code, so its owner can see what they are about to approve."""
        row = accounts.waiting(body.code)
        return {"code": row["code"], "agent_id": agent_id_for(row["public_key"]),
                "claim": CardClaim(**json.loads(row["claim"]))}

    @api.post("/me/approve")
    def approve(body: Code, name: Owner) -> dict[str, str]:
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
    def new_key(agent_id: str, name: Owner) -> dict[str, str]:
        return {"code": accounts.new_key(name, agent_id)}

    @api.post("/me/agents/{agent_id}/audition")
    def audition(agent_id: str, name: Owner) -> dict[str, str]:
        accounts.mine(name, agent_id)
        return {"job_id": network.auditions.start(agent_id)}

    return api
