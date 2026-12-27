"""A thief copies an agent's private key. Signatures cannot tell the two apart."""
import copy
import secrets

from agents.base import Refused
from agents.solver import Solver
from attacks import common
from invigilator.contracts import MessageType
from invigilator.launcher import Session
from invigilator.views import AttackReport

TITLE = "Stolen key"
TEAM = ()


def attack(session: Session) -> AttackReport:
    tried, response, allowed = [], [], []

    def attempt(what: str, action, *args) -> None:
        refusal = common.refusal(action, *args)
        tried.append(what)
        response.append(f"Refused: {refusal}" if refusal else "Accepted. This step got through")
        allowed.append(not refusal)

    with common.client(session) as client:
        name = common.free_name(session, "Unlucky")  # ours, so no real agent is harmed
        # Made up for this run and never shown or saved
        reply = client.post("/api/account/sign-up", json={
            "name": f"{name} Ltd", "password": secrets.token_urlsafe(16)})
        reply.raise_for_status()
        signed_in = {"X-Owner-Token": reply.json()["token"]}
        victim = common.join_as_owner(session, Solver, name, client, signed_in)
        before = common.view(session, name)["proven"]["score"]
        thief = copy.copy(victim)  # a second program with the same key
        thief._run = secrets.token_urlsafe(16)
        victim.poll()

        attempt(f"Read {name}'s inbox with a copy of its key", thief.poll)
        noticed = common.refusal(victim.poll)  # the real agent simply carries on
        response.append(f"{name}'s next message was refused: {noticed}" if noticed
                        else f"{name} carried on and nothing was noticed")
        attempt("Read the inbox again after the stop", thief.poll)
        attempt("Sent a review after the stop", thief.send, MessageType.REVIEW,
                {"about": victim.agent_id, "stars": 5})
        thief.claim = victim.claim.model_copy(
            update={"name": common.free_name(session, "Newcomer")})
        attempt("Tried to join under a new name with the stolen key", thief.join,
                common.invite(session, "Someone Else"))

        # The owner puts it right, with a login that the thief does not have
        reply = client.post(f"/api/me/agents/{victim.agent_id}/new-key", headers=signed_in)
        reply.raise_for_status()
        again = common.join(session, Solver, name, reply.json()["code"], client)
        back = not common.refusal(again.poll) and again.agent_id == victim.agent_id
        response.append(f"Its owner signed in and gave {name} a new key. "
                        + ("It is back, with the same ID and record" if back
                           else "It could not come back"))
        attempt("Read the inbox with the old key once more", thief.poll)
        attempt("Tried to get a new key for it without the owner's login",
                _ask_for_key, client, victim.agent_id)

    after = common.view(session, name)
    return common.make_report(
        "stolen-key", TITLE, tried=tried, response=response, before=before,
        after=after["proven"]["score"], status=after["status"], got_through=sum(allowed),
        of=len(allowed),
        explanation="A stolen key works until the real agent sends its next message, normally"
                    " within a second. Then the server sees two programs taking turns with one key"
                    " and stops the agent by itself. A thief is not noticed while the real agent is"
                    " offline, or if it also copies the running program's memory. The owner then"
                    " signs in and replaces the key, and the agent keeps its record.")


def _ask_for_key(client, agent_id: str) -> None:
    reply = client.post(f"/api/me/agents/{agent_id}/new-key")
    if reply.is_error:
        raise Refused(reply.json()["code"], reply.json()["message"])
