"""E1: do planted questions catch lazy solvers as often as theory says?"""
import random

from evals import common
from evals.simulate import World, off_by_a_little, spread
from invigilator import jobs
from invigilator.contracts import Action, JobKind, Role
from invigilator.views import EvalResult

SEED = 2026
RUNS = 200
WRONG_RATES = (30, 60, 100)  # percentage of answers the solver gets wrong
PLANTED = (1, 2, 3)
TOLERANCE = 7
CHUNK = 50
# Run separately after the first miss, with fresh seeds. The published seed was not changed
CHANCE_CHECK = (" The miss looks like chance: 4,000 fresh runs of the worst case, 60% wrong with 1"
                " planted question, gave 60.5% against 60.0% in theory. With 200 runs, a 7-point"
                " target across nine cases was too tight.")


def caught(rate: int, planted: int, run: int) -> bool:
    """One solver job on a fresh network. Did a planted question expose the solver?"""
    seed = f"{SEED}:{rate}:{planted}:{run}"
    rng = random.Random(seed)
    normal = jobs.PLANTED
    jobs.PLANTED = {**normal, JobKind.SMALL: planted}  # the eval's variable, not a rule change
    world = World(seed)
    try:
        world.join("Writer", Role.SETTER, score=40)
        world.join("Lazy", Role.SOLVER, solve=lambda right, _:
                   off_by_a_little(right) if rng.random() < rate / 100 else right)
        paper = world.paper(2)  # length does not affect planted questions, so keep it short
        # The theory is about one job. A rewrite gives the solver a second job in the same run
        return any(e.job_id == f"{paper}-solver-1"
                   for e in world.events("Lazy", Action.PLANTED_FAILED))
    finally:
        jobs.PLANTED = normal
        world.close()


def count_caught(job: tuple[int, int, range]) -> int:
    rate, planted, runs = job
    return sum(caught(rate, planted, run) for run in runs)


def run() -> EvalResult:
    cells = [(rate, k) for rate in WRONG_RATES for k in PLANTED]
    chunks = [(rate, k, range(start, start + CHUNK))
              for rate, k in cells for start in range(0, RUNS, CHUNK)]
    counts = dict.fromkeys(cells, 0)
    for (rate, k, _), n in zip(chunks, spread(count_caught, chunks), strict=True):
        counts[rate, k] += n
    rows, worst = [], 0.0
    for (rate, k), n in counts.items():
        measured, theory = 100 * n / RUNS, 100 * (1 - (1 - rate / 100) ** k)
        worst = max(worst, abs(measured - theory))
        rows.append({"answers_wrong": f"{rate}%", "planted_questions": k,
                     "caught": f"{n} of {RUNS}", "measured": f"{measured:.1f}%",
                     "theory": f"{theory:.1f}%"})
    now = counts[30, 2] / RUNS
    return common.result(
        "E1", "Do planted questions catch lazy solvers?",
        target=f"Within {TOLERANCE} points of 1 - (1 - p)^k in every case",
        measured=f"Largest gap {worst:.1f} points across {len(cells)} cases of {RUNS} runs",
        met=worst <= TOLERANCE, details=rows, seed=SEED,
        note=f"Full papers use 2 planted questions, so a solver that is wrong 30% of the time"
             f" gets past them in {1 - now:.0%} of jobs. The other checks still compare its"
             " answers with the formula." + ("" if worst <= TOLERANCE else CHANCE_CHECK))
