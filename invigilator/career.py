"""An agent's work history: who gave it each job, what it did, and where it went wrong.

Worked out from the event log, like reputation. Whoever hires reads this before choosing.
"""
import json
from collections.abc import Collection

from pydantic import BaseModel

from invigilator import registry, skills
from invigilator.contracts import HUMAN, Action, JobKind, Role
from invigilator.db import Store

RECENT = 10  # jobs that count as recent form
CLOSE = 4  # fits this near each other are too close for the record alone to decide
WEIGHTS = {"skill": 40, "recent": 25, "planted": 20, "delivered": 15}
ENDINGS = {Action.JOB_PASSED: "passed", Action.WORK_WRONG: "failed",
           Action.PLANTED_FAILED: "failed", Action.JOB_ABANDONED: "not delivered"}
WORST = ("passed", "slip", "not delivered", "failed", "recalled")
DID = {Role.SETTER: "Wrote", Role.SOLVER: "Solved", Role.SYLLABUS: "Reviewed"}
SIDE = {Role.SETTER: "setter_job", Role.SOLVER: "solver_job", Role.SYLLABUS: "syllabus_job"}


class Entry(BaseModel):
    job_id: str
    time: int
    giver: str  # who asked for the work
    task: str
    result: str  # one of WORST
    trouble: str = ""  # what went wrong, in words
    trouble_in: list[str] = []  # the skills it went wrong in
    skills: dict[str, tuple[int, int]] = {}  # questions right and asked
    planted: tuple[int, int] = (0, 0)
    sample: bool = False  # made-up history


class Record(BaseModel):
    """The part of a history that matters for one job."""

    fit: int  # out of 100
    right: int  # questions on the skills this job needs
    asked: int
    sure: int  # the success rate those numbers support, with 95% confidence
    jobs: int
    recent_passed: int
    recent: int
    planted_right: int
    planted_asked: int
    not_delivered: int
    last_trouble: str = ""
    last_trouble_in: list[str] = []
    jobs_since: int = 0


def history(store: Store, agent_id: str) -> list[Entry]:
    """Every finished job, oldest first. Auditions are tests, not work, so they are left out."""
    agent = registry.get(store, agent_id)
    role, found = Role(agent["role"]), {}
    for event in store.events(agent_id=agent_id):
        job_id = event.data.get("recalled_job_id", event.job_id)
        result = "recalled" if event.action == Action.WORK_RECALLED else ENDINGS.get(event.action)
        planted = event.action in (Action.PLANTED_PASSED, Action.PLANTED_FAILED)
        if not job_id or not (result or planted):
            continue
        if job_id not in found:
            entry = (_sample(event, role) if event.origin == "seed"
                     else _entry(store, job_id, role, event.time))
            if entry is None:
                continue
            found[job_id] = entry
        entry = found[job_id]
        if planted:
            passed = event.action == Action.PLANTED_PASSED
            entry.planted = (entry.planted[0] + passed, entry.planted[1] + 1)
            if not passed and (skill := event.data.get("skill")):
                right, asked = entry.skills.get(skill, (0, 0))
                entry.skills[skill] = (right, asked + 1)
                entry.trouble_in = sorted({*entry.trouble_in, skill})
        if result:
            if event.data.get("slip") or (result == "passed" and entry.trouble):
                result = "slip"
            entry.time = event.time
            if WORST.index(result) >= WORST.index(entry.result or "passed"):
                entry.result = result
                if result != "passed":
                    entry.trouble = event.data.get("trouble") or event.reason
    return [entry for entry in found.values() if entry.result]


def _sample(event, role: Role) -> Entry | None:
    data = event.data
    if "skills" not in data or event.action == Action.AUDITION_MARKED:
        return None
    giver = data["giver"]
    return Entry(job_id=event.job_id, time=event.time, result="", sample=True,
                 giver="A person" if giver == HUMAN else giver, skills=data["skills"],
                 task=_task(role, sum(asked for _, asked in data["skills"].values()),
                            data["skills"], 8),
                 trouble=data.get("trouble", ""), trouble_in=data.get("trouble_in", []))


def _entry(store: Store, job_id: str, role: Role, time: int) -> Entry | None:
    job = store.one("SELECT * FROM jobs WHERE job_id = ?", job_id)
    if job is None or job["kind"] == JobKind.AUDITION:
        return None
    paper = store.one("SELECT * FROM papers WHERE paper_id = ?", job["paper_id"])
    counts: dict[str, tuple[int, int]] = {}
    for q in store.all(f"SELECT * FROM questions WHERE {SIDE[role]} = ?", job_id):
        fine = (q["status"] == "approved" if role != Role.SYLLABUS
                else q["status"] in ("approved", "rejected"))
        right, asked = counts.get(q["topic"], (0, 0))
        counts[q["topic"]] = (right + fine, asked + 1)
    if job["requester_id"] == HUMAN:
        giver = "A person"
    else:
        asker = registry.get(store, job["requester_id"])
        giver = f"{asker['name']} ({asker['owner']})"
    payload = json.loads(job["payload"])
    items = len(payload.get("questions", [])) or payload.get("count", 0)
    part = json.loads(job["secret"]).get("part") or json.loads(paper["skills"])
    return Entry(job_id=job_id, time=time, giver=giver, result="", skills=counts,
                 task=_task(role, items, part, paper["school_class"]))


def _task(role: Role, items: int, topics: Collection[str], school_class: int) -> str:
    about = "" if len(topics) == 5 else f" on {_listed(topics)}"
    return f"{DID[role]} {items} questions{about} for Class {school_class}"


def record(store: Store, agent_id: str, role: str, needed: Collection[str]) -> Record:
    return summarise(history(store, agent_id), role, needed)


def summarise(entries: list[Entry], role: str, needed: Collection[str]) -> Record:
    """Weigh a history for one job. Small samples count for less, so one lucky pass is not a record.

    `sure` is the lower end of a 95% interval: 5 of 5 supports 61%, and 50 of 50 supports 94%.
    """
    counted = [e.skills[s] for e in entries for s in needed if s in e.skills]
    right, asked = (sum(pair[i] for pair in counted) for i in (0, 1))
    planted_right, planted_asked = (sum(e.planted[i] for e in entries) for i in (0, 1))
    latest = entries[-RECENT:]
    good = sum(e.result == "passed" for e in latest)
    missing = sum(e.result == "not delivered" for e in entries)
    sure = skills.sure(right, asked) if asked else 0
    parts = {"skill": sure,
             "recent": 100 * (good + 1) / (len(latest) + 2) if entries else 0,
             "planted": skills.sure(planted_right, planted_asked) if planted_asked else 0,
             "delivered": 100 * (len(entries) - missing + 1) / (len(entries) + 2) if entries else 0}
    if role == Role.SETTER:
        del parts["planted"]  # planted questions test only those who check
    weight = sum(WEIGHTS[name] for name in parts)
    troubles = [(i, e) for i, e in enumerate(entries) if e.trouble]
    last = {}
    if troubles:
        at, entry = troubles[-1]
        last = {"last_trouble": entry.trouble, "last_trouble_in": entry.trouble_in,
                "jobs_since": len(entries) - at - 1}
    return Record(fit=round(sum(WEIGHTS[n] * value for n, value in parts.items()) / weight),
                  right=right, asked=asked, sure=sure, jobs=len(entries), recent_passed=good,
                  recent=len(latest), planted_right=planted_right, planted_asked=planted_asked,
                  not_delivered=missing, **last)


def because(candidates: list[dict], chosen: str) -> str:
    """Why this agent, from its own history and next to the runner-up's. Every claim is checked."""
    pick = next(c for c in candidates if c["agent_id"] == chosen)
    rivals = sorted((c for c in candidates if c is not pick), key=lambda c: -c["record"]["fit"])
    mine, topics = pick["record"], list(pick["skills"])
    kind = "this kind of work" if len(topics) != 1 else topics[0]
    said = []
    if mine["asked"]:
        best = rivals and all(mine["sure"] > c["record"]["sure"] for c in rivals)
        said.append(f"It got {mine['right']} of {mine['asked']} questions right on {kind}"
                    + (f", the strongest record of the {len(candidates)}" if best else ""))
    else:
        said.append(f"It has no past jobs on {kind}, only its audition")
    if mine["planted_asked"]:
        every = mine["planted_right"] == mine["planted_asked"]
        said.append(f"It passed {'all ' if every else str(mine['planted_right']) + ' of '}"
                    f"{mine['planted_asked']} hidden tests")
    if mine["last_trouble"]:
        ago = mine["jobs_since"]
        where = f" in {_listed(mine['last_trouble_in'])}" if mine["last_trouble_in"] else ""
        when = "on its latest job" if not ago else f"{ago} job{'s' * (ago > 1)} ago"
        said.append(f"Its last mistake was {when}{where}")
    elif mine["jobs"]:
        said.append(f"No mistakes in {mine['jobs']} jobs")
    if not rivals:
        said.append("Nobody else could take the job")
    elif (theirs := rivals[0]["record"])["fit"] <= mine["fit"]:
        said.append(f"{rivals[0]['name']} came next, with " + (
            f"{theirs['right']} of {theirs['asked']} right" if theirs["asked"]
            else "no past jobs on it"))
    return ". ".join(said)


def _listed(items: Collection[str]) -> str:
    items = list(items)
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"
