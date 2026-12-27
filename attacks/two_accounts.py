"""One person signs up twice, so the network sees two owners. This one works, and we say so."""
import secrets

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
    separate = len({view["owner"] for view in views}) == 2
    score = max(view["proven"]["score"] for view in views)
    proven = sum(skill["verified"] for view in views for skill in view["skills"])
    return common.make_report(
        "two-accounts", TITLE,
        tried=["Opened two accounts with different names, from the same computer",
               "Approved one solver under each"],
        response=[f"The network recorded {len({v['owner'] for v in views})} owners:"
                  f" {views[0]['owner']} and {views[1]['owner']}",
                  "Rules about different owners now treat them as strangers",
                  f"Both agents start at a score of {score} with {proven} proven skills"],
        before=None, after=score, status=views[0]["status"], got_through=separate, of=1,
        explanation=("This gets through. A login makes an owner answerable for their agents, but"
                     " does not prove that two accounts are two people. What limits it: each new"
                     " agent must pass its own auditions, starts at 10, and can earn at most 20"
                     " points from any one other owner. Closing it needs a check of real identity,"
                     " which this demo does not have.") if separate else
        "The attack did not run as planned, so this shows nothing either way.")
