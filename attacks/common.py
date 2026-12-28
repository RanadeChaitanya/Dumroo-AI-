"""Shared by every attack: joining as a cheat, watching the server, and an honest report.

Each attack module has TITLE, TEAM and `attack(session) -> AttackReport`.
"""
import importlib
import time
from collections.abc import Iterable

import httpx

from agents.base import Agent, Refused
from invigilator.db import now_ms
from invigilator.launcher import Session
from invigilator.views import AttackReport

ATTACKS = {"impersonation": "attacks.impersonation", "fake-reviews": "attacks.fake_reviews",
           "fake-skills": "attacks.fake_skills", "bad-work": "attacks.bad_work",
           "good-trial": "attacks.good_trial", "collusion": "attacks.collusion",
           "split-team": "attacks.split_team", "late-cheat": "attacks.late_cheat",
           "hidden-instructions": "attacks.hidden_instructions",
           "red-team": "attacks.red_team",
           "stolen-key": "attacks.stolen_key", "stolen-login": "attacks.stolen_login",
           "false-replies": "attacks.false_replies", "rewrite-log": "attacks.rewrite_log",
           "two-accounts": "attacks.two_accounts"}
MAIN = ("impersonation", "fake-reviews", "bad-work")  # the three every network must face
BLOCKED, PARTLY, THROUGH = "blocked", "partly got through", "got through"
NOT_TESTED = "not tested"  # the bad agent never got the chance, so nothing was proven


def run(name: str, *, mode: str, url: str = "", token: str = "") -> AttackReport:
    """Run one attack on its own temporary network, or on a running one, and save the report."""
    module = importlib.import_module(ATTACKS[name])
    own = getattr(module, "OWN_NETWORK", False)
    if own or not url:
        with Session(module.TEAM, mode=mode) as session:
            report = module.attack(session)
    if url:
        with Session((), mode=mode, url=url, token=token) as session:
            report = report if own else module.attack(session)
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


def wait_for(session: Session, start: int, ready, seconds: float) -> list[dict]:
    """Everything logged since `start`, once `ready(log)` is true or time has run out."""
    deadline = time.monotonic() + seconds
    while True:
        log = events(session, start)
        if ready(log) or time.monotonic() > deadline:
            return log
        time.sleep(0.3)


def audition(session: Session, name: str, start: int) -> list[str]:
    """Wait for an agent's first audition to be marked. Returns the skills it proved."""
    me = view(session, name)["agent_id"]
    wait_for(session, start, lambda log: any(
        e["action"] == "audition_marked" and e["agent_id"] == me for e in log), 120)
    return [s["skill"] for s in view(session, name)["skills"] if s["verified"]]


def free_name(session: Session, base: str) -> str:
    """`base`, or `base 2` and so on, so an attack can run again on the same server."""
    taken = {a["claim"]["name"] for a in session.operator.get("/api/state")["agents"]}
    names = (base if n == 1 else f"{base} {n}" for n in range(1, 1000))
    return next(n for n in names if n not in taken)


def paper_from(session: Session, setter: str, request: dict | None = None) -> str:
    """Ask for a paper while only this setter is free, so that the attack gets its chance.

    Hiring follows work histories, so a busy network would hire an honest setter instead.
    """
    start = last_seq(session)
    away = [a["agent_id"] for a in session.operator.get("/api/state")["agents"]
            if a["claim"]["role"] == "setter" and a["status"] == "active"
            and a["claim"]["name"] != setter]
    try:
        for agent_id in away:
            session.operator.post(f"/api/agents/{agent_id}/stop",
                                  {"reason": "Away, so that the bad agent gets hired"})
        paper_id = session.operator.post("/api/papers", request)["paper_id"]
        wait_for(session, start, lambda log: any(
            e["paper_id"] == paper_id and e["action"] == "hired" for e in log), 15)
    finally:
        for agent_id in away:
            session.operator.post(f"/api/agents/{agent_id}/resume", {"reason": "Back again"})
    return paper_id


def join(session: Session, program: type[Agent], name: str, invite: str,
         client: httpx.Client) -> Agent:
    """Join from inside the attack, without starting another program."""
    cheat = program(name, client, mode=session.mode)
    cheat.join(invite)
    return cheat


def join_as_owner(session: Session, program: type[Agent], name: str, client: httpx.Client,
                  signed_in: dict[str, str], password: str) -> Agent:
    """Join without an invite, and approve the code as the signed-in owner."""
    def approve(_: float) -> None:
        code = cheat.waiting_code
        client.post("/api/me/approve", json={"code": code, "password": password},
                    headers=signed_in).raise_for_status()

    cheat = program(name, client, mode=session.mode, sleep=approve)
    cheat.join()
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
                before: int | None, after: int | None, status: str,
                got_through: int | None, of: int, explanation: str,
                brief: tuple[str, ...] = ()) -> AttackReport:
    """`got_through` counts the steps that worked, out of `of`. None means it never tried."""
    outcome = (NOT_TESTED if got_through is None else BLOCKED if got_through == 0
               else THROUGH if got_through == of else PARTLY)
    return AttackReport(name=name, title=title, tried=list(tried), response=list(response),
                        score_before=before, score_after=after, status_after=status,
                        outcome=outcome, explanation=explanation, brief=brief, ran_at=now_ms())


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
