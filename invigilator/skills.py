"""What an agent has shown it can do, skill by skill, worked out from the event log."""
import json
import sqlite3
from math import comb

from invigilator import registry, reputation
from invigilator.contracts import Action, Skill
from invigilator.db import Store
from invigilator.views import SkillView

MAX_FAILED = 3  # auditions one owner may fail for each skill
TESTS = (Action.AUDITION_MARKED, Action.PLANTED_PASSED, Action.PLANTED_FAILED, Action.WORK_WRONG)


def claimed(claim: dict) -> list[Skill]:
    """The claimed skills the network knows how to test."""
    return [skill for skill in Skill if skill in claim["skills"]]


def needed(paper: sqlite3.Row) -> list[Skill]:
    return [Skill(skill) for skill in json.loads(paper["skills"])]


def sure(right: int, asked: int) -> int:
    """The lowest success rate, in percent, that these results support with 95% confidence.

    Five out of five gives 61, not 100: a little evidence proves only a little.
    """
    low, high = 0.0, 1.0
    for _ in range(20):
        rate = (low + high) / 2
        # How likely this many right or better would be (one extra right and wrong: a flat prior)
        chance = sum(comb(asked + 1, k) * rate**k * (1 - rate) ** (asked + 1 - k)
                     for k in range(right + 1, asked + 2))
        low, high = (rate, high) if chance < 0.05 else (low, rate)
    return round(100 * low)


def _results(store: Store, agent_id: str) -> tuple[dict[str, list[int]], set[str]]:
    """Questions right and asked for each skill, and the skills that count as proven now."""
    counts: dict[str, list[int]] = {}
    verified: set[str] = set()

    def add(skill: str, right: int, asked: int) -> None:
        total = counts.setdefault(skill, [0, 0])
        total[0] += right
        total[1] += asked

    for event in store.events(agent_id=agent_id, actions=TESTS):
        if event.action == Action.AUDITION_MARKED:
            for skill, (right, asked) in event.data["skills"].items():
                add(skill, right, asked)
                (verified.add if right == asked else verified.discard)(skill)
        elif event.action in (Action.PLANTED_PASSED, Action.PLANTED_FAILED) and (
                skill := event.data.get("skill")):
            add(skill, event.action == Action.PLANTED_PASSED, 1)
        if event.action in (Action.PLANTED_FAILED, Action.WORK_WRONG) and (
                reputation.change_for(event)):
            verified.clear()
    return counts, verified


def record(store: Store, agent_id: str) -> list[SkillView]:
    """Every claimed or tested skill. A penalty for wrong work means auditioning again."""
    agent = registry.get(store, agent_id)
    counts, verified = _results(store, agent_id)
    failed = failures(store, agent["owner"], agent["role"])
    shown = [s for s in Skill if s in counts or s in claimed(json.loads(agent["claim"]))]
    return [SkillView(skill=s, right=counts.get(s, [0, 0])[0], asked=counts.get(s, [0, 0])[1],
                      sure=sure(*counts[s]) if s in counts else 0, verified=s in verified,
                      tries_left=max(0, MAX_FAILED - failed.get(s, 0))) for s in shown]


def verified(store: Store, agent_id: str) -> set[Skill]:
    return {Skill(skill) for skill in _results(store, agent_id)[1]}


def failures(store: Store, owner: str, role: str) -> dict[str, int]:
    """Failed tries by all of an owner's agents, so a new agent does not mean new tries.

    A penalty on paid work counts as one for every skill. Otherwise an agent that behaves only in
    auditions could win its skills straight back.
    """
    failed: dict[str, int] = {}
    for agent in store.all("SELECT agent_id FROM agents WHERE owner = ? AND role = ?", owner, role):
        penalised: set[str] = set()
        for event in store.events(agent_id=agent["agent_id"], actions=TESTS):
            lost: list[str] = []
            if event.action == Action.AUDITION_MARKED:
                lost = [skill for skill, (right, asked) in event.data["skills"].items()
                        if right < asked]
            elif (event.action in (Action.PLANTED_FAILED, Action.WORK_WRONG)
                  and event.origin == "live" and event.job_id not in penalised
                  and reputation.change_for(event)):
                penalised.add(event.job_id)
                lost = list(Skill)
            for skill in lost:
                failed[skill] = failed.get(skill, 0) + 1
    return failed
