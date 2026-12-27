"""Made-up work history for the demo agents, so that scores do not all start at 10.

Every event is marked `seed`, and the dashboard labels it as sample history.
"""
import json
import re
from pathlib import Path

from invigilator import registry
from invigilator.contracts import HUMAN, Action, JobKind, Skill
from invigilator.db import Store

PROFILES: dict[str, dict] = json.loads(
    (Path(__file__).resolve().parent.parent / "fixtures" / "history.json")
    .read_text(encoding="utf-8"))
HOUR_MS = 3_600_000


def base_name(name: str) -> str:
    """"LazySolver 2" is LazySolver again: attacks can be repeated on one server."""
    return re.sub(r" [0-9]+$", "", name)


def add_history(store: Store, agent_id: str) -> None:
    """Does nothing for unknown agents, or if the history is already there."""
    agent = registry.get(store, agent_id)
    profile = PROFILES.get(base_name(agent["name"]))
    # The owner comes from the invite, so copying a demo agent's name earns nothing
    if profile is None or profile["owner"] != base_name(agent["owner"]) or not profile["passed"]:
        return
    requesters = [owner for owner, jobs in profile["passed"].items() for _ in range(jobs)]
    requesters[-1:-1] = [None] * profile["wrong"]  # a wrong job, then a good one to make up for it
    total = len(requesters)
    with store.tx():
        if any(e.origin == "seed" for e in store.events(agent_id=agent_id)):
            return
        for number in range(total):
            job = {"agent_id": agent_id, "origin": "seed", "reason": "Sample history",
                   "job_id": f"sample-{agent_id}-{number + 1}",
                   "time": agent["joined"] - (total - number) * HOUR_MS}
            if number < profile["planted_passed"]:
                store.log(Action.PLANTED_PASSED, **job)
            if owner := requesters[number]:
                store.log(Action.JOB_PASSED, **job, data={
                    "kind": JobKind.FULL, "requester_trusted": True, "requester_owner": owner,
                    "requester_id": HUMAN if owner == HUMAN else f"sample-{owner}"})
            else:
                store.log(Action.WORK_WRONG, **job)
        store.log(Action.AUDITION_MARKED, agent_id=agent_id, origin="seed",
                  job_id=f"sample-{agent_id}-audition", time=agent["joined"],
                  reason="Sample history", data={"skills": {skill: [5, 5] for skill in Skill}})
