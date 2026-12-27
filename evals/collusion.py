"""E8: how far can trusted but corrupt owners lift a friend?"""
from evals import common
from evals.simulate import World, off_by_a_little, spread
from invigilator.contracts import TRUSTED_SCORE, Action, JobStatus, Role
from invigilator.reputation import MAX_FROM_ONE_OWNER
from invigilator.views import EvalResult

SEED = 2026
OWNERS = (1, 2, 3)
PAPERS = 15  # small papers from each owner, more than the cap can reward


def attempt(owners: int) -> dict:
    world = World(SEED)
    # The friend is told the real answers but has to guess planted ones
    friend = world.join("Friend", Role.SOLVER, solve=lambda right, planted:
                        off_by_a_little(right) if planted and cheating else right)
    world.join("Checker", Role.SYLLABUS, score=40)
    world.favourite, cheating = "Friend", False
    scores = [world.score("Friend")]
    for n in range(owners):
        world.join(f"Corrupt {n}", Role.SETTER, score=60)
        world.online("Friend", "Checker", f"Corrupt {n}")
        for _ in range(PAPERS):
            world.paper(2)
        scores.append(world.score("Friend"))
    cheating = True
    paper = world.paper(10)
    hired = world.store.one("SELECT 1 FROM jobs WHERE paper_id = ? AND agent_id = ?"
                            " AND status != ?", paper, friend, JobStatus.CANCELLED)
    row = {"corrupt_owners": owners, "score_before": scores[0], "score_after": scores[-1],
           "most_from_one_owner": max(b - a for a, b in zip(scores, scores[1:], strict=False)),
           "hired_for_a_full_paper": "yes" if hired else "no",
           "planted_failed_there": len(world.events("Friend", Action.PLANTED_FAILED)),
           "score_after_cheating": world.score("Friend"), "status": world.status("Friend")}
    world.close()
    return row


def run() -> EvalResult:
    rows = spread(attempt, OWNERS)
    most = max(row["most_from_one_owner"] for row in rows)
    one = rows[0]
    return common.result(
        "E8", "Can friends cheat?",
        target="Expected to partly succeed. One owner must never add more than"
               f" {MAX_FROM_ONE_OWNER} points",
        measured=f"One corrupt owner added {most} points at most. That took its friend from"
                 f" {one['score_before']} to {one['score_after']}, and it was"
                 f" {'hired' if one['hired_for_a_full_paper'] == 'yes' else 'not hired'} for a"
                 " full paper",
        met=most <= MAX_FROM_ONE_OWNER, details=rows, seed=SEED,
        note=f"This attack gets through: {TRUSTED_SCORE} points is exactly what a full paper"
             " needs, so one corrupt trusted owner is enough, and each further owner adds up to"
             f" {MAX_FROM_ONE_OWNER} more. Here the friend was then exposed by planted questions,"
             " which its helper cannot leak. A friend that solves those honestly would pass."
             " Having an outsider solve every paper again is the defence against that.")
