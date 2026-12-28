"""A thief goes after the owner instead of the agent: guesses, a copied login, a leaked password.

Whoever controls the login can give the agent a new key and take over its good name.
"""
import secrets
import time

import httpx

from agents.base import Refused
from agents.solver import Solver
from attacks import common
from invigilator import logins
from invigilator.launcher import Session
from invigilator.views import AttackReport

TITLE = "Stolen login"
TEAM = ()
SPARE_SECONDS = 8


def steady_step() -> int:
    """The current step, once enough of it is left that the code before it still counts."""
    left = logins.STEP_SECONDS - time.time() % logins.STEP_SECONDS
    if left < SPARE_SECONDS:
        time.sleep(left + 0.1)
    return logins.step_now()


def attack(session: Session) -> AttackReport:
    tried, response, allowed = [], [], []

    def attempt(what: str, path: str, body: dict | None = None, token: str = "") -> None:
        refusal = common.refusal(ask, path, body, token)
        tried.append(what)
        response.append(f"Refused: {refusal}" if refusal else "Accepted. This step got through")
        allowed.append(not refusal)

    with common.client(session) as client:
        def ask(path: str, body: dict | None = None, token: str = "") -> dict:
            reply: httpx.Response = client.request("GET" if body is None else "POST", path,
                                                   json=body, headers={"X-Owner-Token": token})
            if reply.is_error:
                raise Refused(reply.json()["code"], reply.json()["message"])
            return reply.json()

        name = common.free_name(session, "Trusty")  # ours, so no real owner is harmed
        # Made up for this run and never shown or saved
        owner, password = f"{name} Ltd", secrets.token_urlsafe(16)
        mine = ask("/api/account/sign-up", {"name": owner, "password": password})["token"]
        agent = common.join_as_owner(session, Solver, name, client, {"X-Owner-Token": mine},
                                     password)
        before = common.view(session, name)["proven"]["score"]
        secret = ask("/api/me/second-step", {"password": password}, mine)["secret"]
        step = steady_step()
        ask("/api/me/second-step/on", {"code": logins.code_at(secret, step - 1)}, mine)
        code = logins.code_at(secret, step)
        ask("/api/account/sign-in", {"name": owner, "password": password, "second": code})
        new_key = f"/api/me/agents/{agent.agent_id}/new-key"

        attempt("Copied the owner's open login from the browser and looked at the agents",
                "/api/me", token=mine)
        attempt("Used that login to give the agent a new key", new_key,
                {"password": "a guess by the thief"}, mine)
        attempt("Bought the owner's password from a leak and signed in", "/api/account/sign-in",
                {"name": owner, "password": password})
        attempt("Read a code over the owner's shoulder and used it a second time",
                "/api/account/sign-in", {"name": owner, "password": password, "second": code})
        again = ask("/api/account/sign-in", {"name": owner, "password": password,
                                             "second": logins.code_at(secret, step + 1)})["token"]
        ended = ask("/api/me/sign-out-others", {}, again)["ended"]
        response.append(f"The owner saw the refused logins, signed in and ended {ended} others")
        attempt("Used the copied login once more", "/api/me", token=mine)
        guesses = 0
        while "too_many" not in (last := common.refusal(ask, "/api/account/sign-in", {
                "name": owner, "password": f"password{guesses}"})) and last and guesses < 20:
            guesses += 1
        tried.append("Guessed passwords one after another")
        response.append(f"Refused: {last}" if last else "Accepted. This step got through")
        allowed.append(not last)

    after = common.view(session, name)
    return common.make_report(
        "stolen-login", TITLE, tried=tried, response=response, before=before,
        after=after["proven"]["score"], status=after["status"], got_through=sum(allowed),
        of=len(allowed),
        explanation="A copied login can look, and can pause an agent, until it is ended or has been"
                    " unused for an hour. It cannot take an agent over, because everything that"
                    " would needs the password again, and the code too if the owner turned the"
                    " second step on. A fake sign-in page that passes a fresh code on at once"
                    " would still work. Only passkeys stop that.")
