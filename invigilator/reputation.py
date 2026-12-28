"""Reputation, worked out from the event log every time and never stored."""
from statistics import median

from invigilator import registry
from invigilator.contracts import HUMAN, START_SCORE, Action, Event, JobKind
from invigilator.db import Store
from invigilator.views import ProvenRecord, ScoreChange

PASS_POINTS = {JobKind.SMALL: 2, JobKind.FULL: 5}
PENALTIES = {Action.JOB_ABANDONED: -5, Action.WORK_WRONG: -15, Action.PLANTED_FAILED: -25}
MAX_SCORE = 100
MAX_FROM_ONE_OWNER = 20


def change_for(event: Event) -> int:
    """Points an event is worth before owner rules, caps and the floor."""
    if event.action == Action.JOB_PASSED and _trusted(event):
        return PASS_POINTS[event.data["kind"]]
    if event.data.get("slip"):  # one wrong answer in a whole job is not a pattern
        return 0
    return PENALTIES.get(event.action, 0)


def history(store: Store, agent_id: str) -> list[ScoreChange]:
    return _history(store.events(agent_id=agent_id), _owners(store, agent_id))


def score(store: Store, agent_id: str) -> int:
    changes = history(store, agent_id)
    return changes[-1].score if changes else START_SCORE


def on_probation(store: Store, agent_id: str) -> bool:
    """After a penalty for wrong work, an agent must pass a small job before a full one."""
    probation = False
    for event in store.events(agent_id=agent_id):
        if event.action == Action.JOB_PASSED:
            probation = False
        elif event.action in (Action.WORK_WRONG, Action.PLANTED_FAILED) and change_for(event):
            probation = True
    return probation


def seconds_per_question(store: Store, agent_id: str) -> float | None:
    """Measured by the server from offer to result, so it includes the agent's own waiting."""
    times = [e.data["took_ms"] / 1000 / e.data["items"] for e in store.events(agent_id=agent_id)
             if e.action == Action.RESULT_RECEIVED and e.data.get("items")]
    return round(median(times), 2) if times else None


def proven(store: Store, agent_id: str) -> ProvenRecord:
    events, owners = store.events(agent_id=agent_id), _owners(store, agent_id)
    changes = _history(events, owners)

    def jobs(*actions: Action) -> set[str]:
        return {e.job_id for e in events if e.action in actions}

    passes = [e for e in events if e.action == Action.JOB_PASSED]
    credited = {e.job_id for e in passes if _counts(e, owners)}
    uncredited = {e.job_id for e in passes} - credited
    wrong = jobs(Action.WORK_WRONG, Action.PLANTED_FAILED)
    abandoned = jobs(Action.JOB_ABANDONED)
    recalled = {e.data["recalled_job_id"] for e in events if e.action == Action.WORK_RECALLED}
    passed = credited - wrong - recalled

    # Friends' jobs must not improve the card, but failures always count.
    planted_passed = sum(
        e.action == Action.PLANTED_PASSED and e.job_id not in uncredited for e in events)
    planted_failed = sum(e.action == Action.PLANTED_FAILED for e in events)
    delivered = len(credited | wrong)
    return ProvenRecord(
        score=changes[-1].score if changes else START_SCORE,
        jobs_passed=len(passed),
        jobs_failed=len(wrong | abandoned),
        planted_passed=planted_passed,
        planted_total=planted_passed + planted_failed,
        quality=_percent(len(passed), len(passed) + len(wrong)),
        reliability=_percent(delivered, delivered + len(abandoned)),
        honesty=_percent(planted_passed, planted_passed + planted_failed),
        from_seed=any(e.origin == "seed" for e in events),
    )


def _history(events: list[Event], owners: set[str]) -> list[ScoreChange]:
    """A running balance between 10 and 100, so lost points can be earned back."""
    earned_by_job: dict[str, tuple[str, int]] = {}  # job -> (requester's owner, points)
    paid: set[str] = set()
    current, changes = START_SCORE, []
    for event in events:
        points = change_for(event)
        if points > 0:
            if event.job_id in paid or not _counts(event, owners):
                points = 0
            else:
                paid.add(event.job_id)
                source = event.data["requester_owner"]
                room = MAX_SCORE - current
                if event.data["requester_id"] != HUMAN:
                    from_owner = sum(p for o, p in earned_by_job.values() if o == source)
                    room = min(room, MAX_FROM_ONE_OWNER - from_owner)
                points = min(points, room)
                earned_by_job[event.job_id] = (source, points)
        elif event.action == Action.WORK_RECALLED:
            points = -earned_by_job.pop(event.data["recalled_job_id"], ("", 0))[1]
        new = max(START_SCORE, current + points)
        changes.append(ScoreChange(event=event, change=new - current, score=new))
        current = new
    return changes


def _owners(store: Store, agent_id: str) -> set[str]:
    """The owner, and any other account that looks like the same person."""
    row = store.one("SELECT owner FROM agents WHERE agent_id = ?", agent_id)
    return registry.circle(store, row["owner"]) if row else set()


def _trusted(event: Event) -> bool:
    return event.data["requester_id"] == HUMAN or event.data["requester_trusted"]


def _counts(event: Event, owners: set[str]) -> bool:
    """A passed job counts only if a trusted requester with another owner asked for it."""
    return _trusted(event) and event.data["requester_owner"] not in owners


def _percent(good: int, total: int) -> int:
    # +1 and +2 stop one lucky job from showing as 100%
    return round(100 * (good + 1) / (total + 2))
