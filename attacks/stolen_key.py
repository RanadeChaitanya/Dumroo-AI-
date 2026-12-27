"""A thief copies an agent's private key. Signatures cannot tell the two apart."""
import copy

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
        victim = common.join(session, Solver, name, common.invite(session, f"{name} Ltd"),
                             client)
        before = common.view(session, name)["proven"]["score"]
        thief = copy.copy(victim)  # a second copy of the same key

        attempt(f"Read {name}'s inbox with a copy of its key", thief.poll)
        session.operator.post(f"/api/agents/{victim.agent_id}/stop",
                              {"reason": "Its owner says the key was stolen"})
        response.append(f"A person stopped {name}")
        attempt("Read the inbox again after the stop", thief.poll)
        attempt("Sent a review after the stop", thief.send, MessageType.REVIEW,
                {"about": victim.agent_id, "stars": 5})
        thief.claim = victim.claim.model_copy(
            update={"name": common.free_name(session, "Newcomer")})
        attempt("Tried to join under a new name with the stolen key", thief.join,
                common.invite(session, "Someone Else"))

    after = common.view(session, name)
    return common.make_report(
        "stolen-key", TITLE, tried=tried, response=response, before=before,
        after=after["proven"]["score"], status=after["status"], got_through=sum(allowed),
        of=len(allowed),
        explanation="A stolen key works until a person notices and stops the agent, because its"
                    " signatures are genuine. Stopping it shuts the thief out, but the real agent"
                    " too: we have no way to swap in a new key and keep the reputation.")
