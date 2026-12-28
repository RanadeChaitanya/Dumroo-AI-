"""Rules on who may be hired. The hiring agent chooses from what is left."""
import json
import random
import sqlite3
from collections.abc import Collection

from invigilator import career, registry, reputation, skills
from invigilator.contracts import (
    TRUSTED_SCORE,
    AgentStatus,
    Ground,
    JobKind,
    JobStatus,
    Measure,
    Role,
    Skill,
)
from invigilator.db import Store, now_ms

MAX_RULED_OUT = 12  # listed in the log for each hire
LOWER_IS_BETTER = {Measure.FAILED, Measure.SPEED}


def is_newcomer(store: Store, agent_id: str) -> bool:
    """Not yet trusted with full papers: too few points, or back after a penalty."""
    return (reputation.score(store, agent_id) < TRUSTED_SCORE
            or reputation.on_probation(store, agent_id))


def consider(store: Store, role: Role, needed: Collection[Skill], school_class: int, kind: JobKind,
             requester_owner: str, exclude: Collection[str] = (), now: int | None = None,
             newcomers: bool = False,
             applied: Collection[str] | None = None) -> tuple[list[sqlite3.Row], list[dict]]:
    """Who may take this job, and why each other agent that is here may not.

    It must have proven every skill in `needed` in an audition. Claiming one counts for nothing.
    On a newcomers' turn, established agents stand aside if any newcomer can do the job.
    `applied` lists who answered the opening. None means it was not on the job board.
    """
    now = now_ms() if now is None else now
    same_person = registry.circle(store, requester_owner)
    busy = {r["agent_id"] for r in store.all(
        "SELECT agent_id FROM jobs WHERE status IN (?, ?)", JobStatus.OFFERED, JobStatus.WORKING)}
    able, out = [], []
    for row in store.all("SELECT * FROM agents WHERE role = ? AND status = ? ORDER BY agent_id",
                         role, AgentStatus.ACTIVE):
        if not registry.is_online(row, now):
            continue
        why = ""
        if row["owner"] == requester_owner:
            why = "It has the same owner as the agent that is hiring"
        elif row["owner"] in same_person:
            why = "Its owner looks like the same person as the owner that is hiring"
        elif row["agent_id"] in exclude:
            why = "It already failed, left or is in dispute on this job"
        elif row["agent_id"] in busy:
            why = "It is busy with another job"
        elif school_class not in json.loads(row["claim"])["classes"]:
            why = f"It does not cover Class {school_class}"
        elif missing := [s for s in needed if s not in skills.verified(store, row["agent_id"])]:
            why = f"It has not proven: {', '.join(missing)}"
        elif kind != JobKind.SMALL and is_newcomer(store, row["agent_id"]):
            why = (f"This job needs a score of {TRUSTED_SCORE}, and a passed job since its last"
                   " penalty")
        if why:
            out.append({"agent_id": row["agent_id"], "name": row["name"], "why": why})
        else:
            able.append(row)
    if newcomers and (new := [r for r in able if is_newcomer(store, r["agent_id"])]):
        out += [{"agent_id": r["agent_id"], "name": r["name"],
                 "why": "This small paper is a newcomers' turn"} for r in able if r not in new]
        able = new
    if applied is not None:
        out += [{"agent_id": r["agent_id"], "name": r["name"], "why": "It did not apply"}
                for r in able if r["agent_id"] not in applied]
        able = [r for r in able if r["agent_id"] in applied]
    return able, out[:MAX_RULED_OUT]


def eligible(*args, **kwargs) -> list[sqlite3.Row]:
    """Agents that may take this job. See `consider`."""
    return consider(*args, **kwargs)[0]


def facts(store: Store, row: sqlite3.Row, needed: Collection[Skill]) -> dict:
    """What the network has measured about an agent. Its owner's own words are left out."""
    return {
        "agent_id": row["agent_id"],
        "name": row["name"],
        "proven": reputation.proven(store, row["agent_id"]).model_dump(),
        "skills": {view.skill: {"right": view.right, "asked": view.asked, "sure": view.sure}
                   for view in skills.record(store, row["agent_id"]) if view.skill in needed},
        "seconds": reputation.seconds_per_question(store, row["agent_id"]),
        "record": career.record(store, row["agent_id"], row["role"], needed).model_dump(),
    }


def compare(store: Store, role: Role, needed: Collection[Skill], *args,
            rng: random.Random, size: int = 3, **kwargs) -> tuple[list[dict], list[dict]]:
    """The best few by score, in random order so that being listed first means nothing.

    Only measured facts and the name are sent. The owner's own words never reach a hiring agent,
    so no wording can win a job.
    """
    able, out = consider(store, role, needed, *args, **kwargs)
    candidates = [facts(store, row, needed) for row in able]
    rng.shuffle(candidates)  # ties for the last place are settled by chance too
    candidates.sort(key=lambda c: c["proven"]["score"], reverse=True)
    out += [{"agent_id": c["agent_id"], "name": c["name"],
             "why": f"The shortlist has {size} places, and others had a better score"}
            for c in candidates[size:]]
    candidates = candidates[:size]
    rng.shuffle(candidates)
    return candidates, out


def shortlist(*args, **kwargs) -> list[dict]:
    return compare(*args, **kwargs)[0]


# ---- checking the reasons a hiring agent gives ----


def measured(candidate: dict, measure: Measure) -> float | None:
    if measure == Measure.SPEED:
        return candidate["seconds"]
    if measure == Measure.TESTS:
        return sum(skill["right"] for skill in candidate["skills"].values())
    return candidate["proven"][measure]


def check_grounds(candidates: list[dict], chosen: str, grounds: list[Ground]) -> list[dict]:
    """Compare each reason with the facts the shortlist gave. `holds` says whether it is true."""
    pick = next(c for c in candidates if c["agent_id"] == chosen)
    others = [c for c in candidates if c is not pick]
    checked = []
    for ground in grounds:
        its = measured(pick, ground.measure)
        rest = [measured(c, ground.measure) for c in others]
        if its is None or None in rest or not rest:
            holds, best = False, None
        else:
            best = min(rest) if ground.measure in LOWER_IS_BETTER else max(rest)
            ahead = its < best if ground.measure in LOWER_IS_BETTER else its > best
            holds = ahead if ground.versus == "better" else ahead or its == best
        checked.append({**ground.model_dump(mode="json"), "its": its, "next_best": best,
                        "holds": holds})
    return checked


def why_best(candidates: list[dict], chosen: str) -> str:
    """The network's own rule in words, with the numbers behind it."""
    pick = next(c for c in candidates if c["agent_id"] == chosen)
    others = [c for c in candidates if c is not pick]
    if all(c.get("record", {}).get("jobs") for c in candidates):
        return career.because(candidates, chosen)
    if not others:
        return "The only eligible agent"
    score, rest = pick["proven"]["score"], max(c["proven"]["score"] for c in others)
    if score > rest:
        return f"Highest score of {len(candidates)} eligible agents, {score} against {rest}"
    rivals = [c["seconds"] for c in others if c["proven"]["score"] == score]
    faster = pick["seconds"] is not None and all(s is None or s > pick["seconds"] for s in rivals)
    return (f"Equal highest score of {len(candidates)} eligible agents, {score}"
            + (", and the fastest of those" if faster else ""))


def true_grounds(candidates: list[dict], chosen: str) -> list[dict]:
    """Every measure on which the pick really is ahead of all the others."""
    found = check_grounds(candidates, chosen, [Ground(measure=m, versus="better")
                                               for m in Measure])
    return [ground for ground in found if ground["holds"]]
