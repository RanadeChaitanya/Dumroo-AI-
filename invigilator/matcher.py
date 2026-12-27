"""Rules on who may be hired. The hiring agent chooses from what is left."""
import json
import random
import sqlite3
from collections.abc import Collection

from invigilator import registry, reputation, skills
from invigilator.contracts import TRUSTED_SCORE, AgentStatus, JobKind, JobStatus, Role, Skill
from invigilator.db import Store, now_ms


def eligible(store: Store, role: Role, needed: Collection[Skill], school_class: int, kind: JobKind,
             requester_owner: str, exclude: Collection[str] = (),
             now: int | None = None) -> list[sqlite3.Row]:
    """Agents that may take this job. The role decides permissions, so matching it covers both.

    It must have proven every skill in `needed` in an audition. Claiming one counts for nothing.
    """
    now = now_ms() if now is None else now
    rows = store.all(
        "SELECT * FROM agents WHERE role = ? AND status = ? AND owner != ? AND agent_id NOT IN"
        " (SELECT agent_id FROM jobs WHERE status IN (?, ?)) ORDER BY agent_id",
        role, AgentStatus.ACTIVE, requester_owner, JobStatus.OFFERED, JobStatus.WORKING,
    )
    return [
        row for row in rows
        if row["agent_id"] not in exclude
        and registry.is_online(row, now)
        and school_class in json.loads(row["claim"])["classes"]
        and set(needed) <= skills.verified(store, row["agent_id"])
        and (kind == JobKind.SMALL
             or (reputation.score(store, row["agent_id"]) >= TRUSTED_SCORE
                 and not reputation.on_probation(store, row["agent_id"])))
    ]


def shortlist(store: Store, role: Role, needed: Collection[Skill], school_class: int, kind: JobKind,
              requester_owner: str, exclude: Collection[str] = (), now: int | None = None,
              *, rng: random.Random, size: int = 3) -> list[dict]:
    """The best few by score, in random order so that being listed first means nothing.

    Only measured facts and the name are sent. The owner's own words never reach a hiring agent,
    so no wording can win a job.
    """
    candidates = [
        {
            "agent_id": row["agent_id"],
            "name": row["name"],
            "proven": reputation.proven(store, row["agent_id"]).model_dump(),
            "skills": {view.skill: {"right": view.right, "asked": view.asked, "sure": view.sure}
                       for view in skills.record(store, row["agent_id"]) if view.skill in needed},
        }
        for row in eligible(store, role, needed, school_class, kind, requester_owner, exclude, now)
    ]
    rng.shuffle(candidates)  # ties for the last place are settled by chance too
    candidates.sort(key=lambda c: c["proven"]["score"], reverse=True)
    candidates = candidates[:size]
    rng.shuffle(candidates)
    return candidates
