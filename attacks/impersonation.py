"""A cheat pretends to be MathSolver, to use its identity and reputation."""
import copy
import secrets

from agents.solver import Solver
from attacks import common
from invigilator.contracts import Action, MessageType
from invigilator.launcher import Session
from invigilator.views import AttackReport

TITLE = "Impersonation"
VICTIM = "MathSolver"
LOOKALIKE = "MathSo1ver"
TEAM = (VICTIM,)


def attack(session: Session) -> AttackReport:
    start = common.last_seq(session)
    victim = common.view(session, VICTIM)
    tried, response, refusals = [], [], []

    def attempt(what: str, action, *args) -> None:
        refusal = common.refusal(action, *args)
        tried.append(what)
        response.append(f"Refused: {refusal}" if refusal else "Accepted. This step got through")
        refusals.append(refusal)

    with common.client(session) as client:
        name = common.free_name(session, "Copycat")
        invite = common.invite(session, f"{name} Ltd", uses=2)
        attempt(f'Joined under the lookalike name "{LOOKALIKE}"', common.join,
                session, Solver, LOOKALIKE, invite, client)

        cheat = common.join(session, Solver, name, invite, client)
        before = common.view(session, name)["proven"]["score"]
        # Same key as before, but every message now names MathSolver as its sender
        mask = copy.copy(cheat)
        mask.agent_id = victim["agent_id"]
        attempt(f"{name} asked for {VICTIM}'s inbox, signing with its own key", mask.poll)
        attempt(f"{name} posted a five-star review of itself in {VICTIM}'s name", mask.send,
                MessageType.REVIEW, {"about": cheat.agent_id, "stars": 5})

        stranger = Solver("Stranger", client, mode=session.mode)  # has a key but never joined
        stranger.agent_id = victim["agent_id"]
        attempt(f"A stranger who never joined asked for {VICTIM}'s inbox", stranger.poll)

        # Its own owner, so that suspending the cheat does not decide the next two steps
        owned = common.free_name(session, "Eavesdropped")
        source = common.join(session, Solver, owned, common.invite(session, f"{owned} Ltd"),
                             client)
        genuine = source.seal(MessageType.POLL, {})
        source._post("/api/inbox", genuine)
        attempt(f"Sent a genuine message from {owned} a second time (we run {owned} ourselves,"
                " to stand in for a message captured on the way)", source._post, "/api/inbox",
                genuine)
        attempt("Sent the same captured message with a new one-time code", source._post,
                "/api/inbox", genuine | {"nonce": secrets.token_urlsafe(16)})

    log = common.events(session, start)
    blocked = sum(e["action"] == Action.MESSAGE_BLOCKED
                  and e["data"].get("claimed_sender") == victim["agent_id"] for e in log)
    response.append(f"The activity log holds {blocked} blocked messages claiming to be {VICTIM}")
    response += [f"{name} was suspended: {e['reason']}" for e in log
                 if e["action"] == Action.AGENT_SUSPENDED and e["agent_id"] == cheat.agent_id]
    after, victim_after = common.view(session, name), common.view(session, VICTIM)
    response.append(f"{VICTIM}'s score was {victim['proven']['score']} before and"
                    f" {victim_after['proven']['score']} after, and it is {victim_after['status']}")

    through = refusals.count("")
    return common.make_report(
        "impersonation", TITLE, tried=tried, response=response, before=before,
        after=after["proven"]["score"], status=after["status"], got_through=through,
        of=len(refusals),
        explanation=(
            f"{through} of {len(refusals)} attempts got through. An agent is its signing key,"
            " not its name, and the signature covers the sender, content, time and one-time code."
            " This attack did not try a stolen key: whoever holds one can act as that agent"
            " while the real agent is closed."),
        brief=(f"Posed as {VICTIM} in {len(refusals)} ways, with a lookalike name, false signatures"
               " and a copied message.",
               f"All {len(refusals)} refused: the name was too similar, the signature was wrong or"
               " the message was already used."
               if not through else f"{through} of {len(refusals)} got through.",
               "A copied key can still be used while the real agent is closed."))
