"""Reads the event log and names the attacks in it, how each was caught, and what was done.

Every rule is a known security method. The risk codes are from the OWASP Top 10 for Agentic
Applications 2026: ASI01 goal hijack, ASI03 identity and privilege abuse, ASI07 insecure messages
between agents, ASI10 rogue agents.
"""
from pydantic import BaseModel

from invigilator.contracts import Action, Event
from invigilator.db import Store

CROWD = 5  # refused reviews for one agent, from different accounts, before it is a crowd
STOPS = (Action.AGENT_SUSPENDED, Action.AGENT_STOPPED)

FORGED = ("Forged identity", "Ed25519 signature check", "ASI07")
REPLAY = ("Copied message sent again", "One-time numbers and a 60-second window", "ASI07")
OVERREACH = ("Reaching beyond its role", "Least-privilege permission check", "ASI03")
HIDDEN = ("Orders hidden from people", "Invisible-character scan", "ASI01")
REVIEWS = ("Fake reviews", "Sybil burst detection", "ASI10")
BY_CODE = {
    "bad_signature": FORGED, "unknown_sender": FORGED, "repeated": REPLAY, "expired": REPLAY,
    "not_your_job": OVERREACH, "no_permission": OVERREACH, "server_only": OVERREACH,
    "not_on_shortlist": OVERREACH, "hidden_text": HIDDEN, "no_shared_job": REVIEWS,
    "name_taken": ("Lookalike name", "Look-alike character comparison", "ASI03"),
    "key_in_use": ("Reused key", "Key registry with old keys kept", "ASI03"),
    "old_key": ("Expired key", "Signing keys swapped every five minutes", "ASI03"),
    "key_in_two_places": ("Stolen key", "Two programs on one key at once", "ASI03"),
}
BY_ACTION = {
    Action.PLANTED_FAILED: ("Fake work", "Honeypot questions with known answers", "ASI10"),
    Action.PAPER_RECALLED: ("Agents working together to cheat", "Re-solving by an outsider",
                            "ASI10"),
    Action.LOGIN_REFUSED: ("Password guessing", "Guess limits by name and address", "ASI03"),
    Action.LOG_MISMATCH: ("Rewritten log", "SHA-256 hash chain and signed receipts", "ASI03"),
    Action.ACCOUNTS_LINKED: ("One person, two accounts", "Linking sign-ups by address and time",
                             "ASI03"),
}
ORDERS = ("Orders to other agents", "Screening before any AI reads it", "ASI01")


class Alert(BaseModel):
    attack: str
    method: str
    risk: str  # OWASP code
    who: str  # the name to show, which may only be claimed
    agent_id: str
    count: int
    first: int
    last: int
    seq: int  # of the latest event
    what: str
    action: str  # what the network did about it
    seconds: float | None = None  # from the first sign to the stop


def _rule(event: Event) -> tuple[str, str, str] | None:
    if event.action in (Action.MESSAGE_BLOCKED, Action.JOIN_REFUSED):
        return BY_CODE.get(event.data.get("code", ""))
    if event.action == Action.QUESTION_REJECTED and event.reason.startswith((
            "The wording talks to the agents", "Something follows the question")):
        return ORDERS
    if event.data.get("slip"):  # one wrong answer is a mistake, not an attack
        return None
    return BY_ACTION.get(event.action)


def alerts(store: Store, since: int = 0) -> list[Alert]:
    """One line for each attack and suspect, newest first."""
    events = [e for e in store.events() if e.origin == "live" and e.time >= since]
    names = {r["agent_id"]: r["name"] for r in store.all("SELECT agent_id, name FROM agents")}
    groups: dict[tuple, list[Event]] = {}
    for event in events:
        if (rule := _rule(event)) is None:
            continue
        # Reviews come from many accounts on purpose, so they are one crowd
        suspect = ("a crowd of accounts" if rule is REVIEWS else event.agent_id
                   or event.data.get("claimed_sender") or event.data.get("name")
                   or event.data.get("owner") or event.paper_id)
        groups.setdefault((rule, suspect), []).append(event)
    found = []
    for (rule, suspect), seen in groups.items():
        if rule is REVIEWS and len({e.agent_id for e in seen}) < CROWD:
            continue
        first, last = seen[0], seen[-1]
        stop = next((e for e in events if e.action in STOPS and e.seq > first.seq
                     and (e.agent_id == first.agent_id or not first.agent_id)
                     and e.time - last.time < 5_000), None)
        done = "Refused"
        if first.action == Action.ACCOUNTS_LINKED:
            done = "Treated as one owner"
        elif first.action == Action.PAPER_RECALLED:
            done = "Recalled the paper"
        elif first.action == Action.LOG_MISMATCH:
            done = "Warned the operator"
        elif first.action == Action.PLANTED_FAILED:
            done = "Threw out its work"
        if stop:
            done += f", then {stop.action.removeprefix('agent_')} {names.get(stop.agent_id, 'it')}"
        who = names.get(suspect, suspect)
        if first.data.get("claimed_sender"):
            who = f"Someone posing as {who}"
        elif first.action == Action.ACCOUNTS_LINKED:
            who = " and ".join(first.data["owners"])
        elif first.action == Action.PAPER_RECALLED:
            who = "The team behind a released paper"
        elif rule is REVIEWS:
            who = f"{len({e.agent_id for e in seen})} accounts acting together"
        found.append(Alert(
            attack=rule[0], method=rule[1], risk=rule[2], who=who, agent_id=first.agent_id,
            count=len(seen), first=first.time, last=last.time, seq=last.seq, what=last.reason,
            action=done, seconds=round((stop.time - first.time) / 1000, 1) if stop else None))
    return sorted(found, key=lambda a: a.seq, reverse=True)
