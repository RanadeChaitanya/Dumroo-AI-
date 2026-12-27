"""Shared by every attack: joining as a cheat, watching the server, and an honest report.

Each attack module has TITLE, TEAM and `attack(session) -> AttackReport`.
"""
import importlib
from collections.abc import Iterable

import httpx

from agents.base import Agent, Refused
from invigilator.db import now_ms
from invigilator.launcher import Session
from invigilator.views import AttackReport

ATTACKS = {"impersonation": "attacks.impersonation", "fake-reviews": "attacks.fake_reviews",
           "bad-work": "attacks.bad_work", "collusion": "attacks.collusion",
           "late-cheat": "attacks.late_cheat",
           "stolen-key": "attacks.stolen_key"}
BLOCKED, PARTLY, THROUGH = "blocked", "partly got through", "got through"


def run(name: str, *, mode: str, url: str = "", token: str = "") -> AttackReport:
    """Run one attack on its own temporary network, or on a running one, and save the report."""
    module = importlib.import_module(ATTACKS[name])
    team = () if url else module.TEAM
    with Session(team, mode=mode, url=url, token=token) as session:
        report = module.attack(session)
        session.operator.post("/api/attack-reports", report.model_dump(mode="json"))
    return report


def view(session: Session, name: str) -> dict:
    """The network's current view of an agent, found by name."""
    agents = session.operator.get("/api/state")["agents"]
    return next(a for a in agents if a["claim"]["name"] == name)


def last_seq(session: Session) -> int:
    """Where the activity log ends now, so an attack can look only at what it caused."""
    state = session.operator.get("/api/state", after=0)
    return max((e["seq"] for e in state["events"]), default=0)


def events(session: Session, after: int) -> list[dict]:
    """All events since `after`, following pages."""
    found = []
    # The server reads 0 as "show me the newest", so an empty log needs -1
    while page := session.operator.get("/api/state", after=after or -1)["events"]:
        found += page
        after = page[-1]["seq"]
    return found


def free_name(session: Session, base: str) -> str:
    """`base`, or `base 2` and so on, so an attack can run again on the same server."""
    taken = {a["claim"]["name"] for a in session.operator.get("/api/state")["agents"]}
    names = (base if n == 1 else f"{base} {n}" for n in range(1, 1000))
    return next(n for n in names if n not in taken)


def join(session: Session, program: type[Agent], name: str, invite: str,
         client: httpx.Client) -> Agent:
    """Join from inside the attack, without starting another program."""
    cheat = program(name, client, mode=session.mode)
    cheat.join(invite)
    return cheat


def invite(session: Session, owner: str, uses: int = 1) -> str:
    return session.operator.post("/api/invites", {"owner": owner, "uses": uses})["code"]


def client(session: Session) -> httpx.Client:
    return httpx.Client(base_url=session.url, timeout=15, trust_env=False)


def refusal(action, *args, **kwargs) -> str:
    """Try something. Returns the server's refusal, or an empty string if it was allowed."""
    try:
        action(*args, **kwargs)
    except Refused as error:
        return f"{error} ({error.code})"
    return ""


def make_report(name: str, title: str, *, tried: Iterable[str], response: Iterable[str],
                before: int | None, after: int | None, status: str, got_through: int, of: int,
                explanation: str) -> AttackReport:
    """`got_through` counts the steps that worked, as measured, out of `of`."""
    outcome = BLOCKED if got_through == 0 else THROUGH if got_through == of else PARTLY
    return AttackReport(name=name, title=title, tried=list(tried), response=list(response),
                        score_before=before, score_after=after, status_after=status,
                        outcome=outcome, explanation=explanation, ran_at=now_ms())


def show(report: AttackReport) -> None:
    print(f"\n{report.title}: {report.outcome}")
    for heading, lines in (("What it tried", report.tried),
                           ("How the network responded", report.response)):
        print(f"\n{heading}")
        for line in lines:
            print(f"  - {line}")
    print(f"\nIts reputation: {report.score_before} before, {report.score_after} after"
          f" ({report.status_after})")
    print(f"\n{report.explanation}")
