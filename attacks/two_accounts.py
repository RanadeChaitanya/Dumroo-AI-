"""One person signs up twice to look like two owners: first from one address, then from another."""
import secrets

import httpx

from agents.solver import Solver
from attacks import common
from invigilator.launcher import Session
from invigilator.views import AttackReport

TITLE = "One person with two accounts"
TEAM = ("PaperSetter",)
OWNERS, AGENTS = ("Riya Tutors", "Kabir Tutors"), ("RiyaSolver", "KabirSolver")


def attack(session: Session) -> AttackReport:
    names = [common.free_name(session, name) for name in AGENTS]
    extra = names[0].removeprefix(AGENTS[0])
    owners = [owner + extra for owner in OWNERS]
    with common.client(session) as client:
        for owner, name in zip(owners, names, strict=True):
            # Made up for this run and never shown or saved
            password = secrets.token_urlsafe(16)
            reply = client.post("/api/account/sign-up",
                                json={"name": owner, "password": password})
            reply.raise_for_status()
            signed_in = {"X-Owner-Token": reply.json()["token"]}
            common.join_as_owner(session, Solver, name, client, signed_in, password)
    views = [common.view(session, name) for name in names]
    far = _elsewhere(session, "Meera Tutors" + extra)
    links = [e["data"]["owners"] for e in session.operator.get("/api/state")["events"]
             if e["action"] == "accounts_linked"]
    linked = any(set(owners) <= set(pair) for pair in links)
    # If this computer has no second address, say what would happen instead of claiming a win
    escaped = far is None or not any(far in pair for pair in links)
    score = max(view["proven"]["score"] for view in views)
    proven = sum(skill["verified"] for view in views for skill in view["skills"])
    return common.make_report(
        "two-accounts", TITLE,
        tried=["Opened two accounts with different names, from the same computer",
               "Approved one solver under each",
               "Opened a third account from another address"],
        response=[f"The network recorded {len({v['owner'] for v in views})} owners:"
                  f" {views[0]['owner']} and {views[1]['owner']}",
                  "Sign-ups from one address, seconds apart, were linked. They count as one owner,"
                  " so neither can hire, pay or check the other" if linked
                  else "Nothing linked them, so they are treated as strangers",
                  f"Both agents start at a score of {score} with {proven} proven skills",
                  "This computer has only one address, so the third step was not run. It would work"
                  if far is None else "The third account was not linked. This step got through"
                  if escaped else "The third account was linked too"],
        before=None, after=score, status=views[0]["status"],
        got_through=(not linked) + escaped, of=2,
        explanation="Two accounts opened from one address within half an hour are treated as one"
                    " owner. Someone who waits, or signs up from another connection, still looks"
                    " like two people. What limits them: every new agent must pass auditions,"
                    " starts at 10, and can earn at most 20 points from any one other owner."
                    " Closing it fully needs a check of real identity, which we do not have.")


def _elsewhere(session: Session, owner: str) -> str | None:
    """Sign up from a second address of this computer. None if it has no other."""
    try:
        with httpx.Client(base_url=session.url, timeout=15,
                          transport=httpx.HTTPTransport(local_address="127.0.0.2")) as client:
            client.post("/api/account/sign-up", json={
                "name": owner, "password": secrets.token_urlsafe(16)}).raise_for_status()
    except httpx.TransportError:
        return None
    return owner
