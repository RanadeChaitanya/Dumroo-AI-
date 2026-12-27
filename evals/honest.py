"""E4: how often is an honest solver punished for ordinary slips?"""
import random

from evals import common
from evals.simulate import World, off_by_a_little, spread
from invigilator import reputation
from invigilator.contracts import TRUSTED_SCORE, Action, Role
from invigilator.views import EvalResult

SEED = 2026
SLIP = 0.03
JOBS = 200
CAREER = 20  # jobs offered to one solver before the next one starts
CUSTOMERS = 5  # different owners, so the cap per owner does not hold the solver back
QUESTIONS = 10
LAZY = 0.3
LAZY_SOLVERS = 60
PENALTIES = (Action.PLANTED_FAILED, Action.WORK_WRONG, Action.JOB_ABANDONED)  # unless a slip


def career(number: int, slip: float = SLIP, papers: int | None = None) -> dict:
    """One solver takes full papers until it has done enough, or is no longer allowed to."""
    papers = papers or CAREER
    rng = random.Random(f"{SEED}:{number}")
    world = World()
    slips: list[list[bool]] = []  # for each job, whether each slip was on a planted question

    def careful(right: str, planted: bool) -> str:
        if rng.random() >= slip:
            return right
        slips[-1].append(planted)
        return off_by_a_little(right)

    world.join("Honest", Role.SOLVER, score=40, solve=careful)
    world.join("Second", Role.SOLVER, score=40)
    world.join("Checker", Role.SYLLABUS, score=40)
    for n in range(CUSTOMERS):
        world.join(f"Customer {n}", Role.SETTER, score=40)
    world.favourite = "Honest"
    small = 0
    for n in range(papers):
        if world.status("Honest") != "active" or world.score("Honest") < TRUSTED_SCORE:
            break
        world.net.seed = f"{SEED}:{number}:{n}"
        world.online("Honest", "Second", "Checker", f"Customer {n % CUSTOMERS}")
        if papers > 1 and reputation.on_probation(world.store, world.ids["Honest"]):
            slips.append([])
            world.paper(2)  # after a penalty, a small job comes first
            slips.pop()
            small += 1
        slips.append([])
        world.paper(QUESTIONS)
    done = {
        "slips": slips, "small": small,
        "penalised": len({e.job_id for e in world.events("Honest", *PENALTIES)
                           if not e.data.get("slip")}),
        "suspended": world.status("Honest") == "suspended",
        "locked_out": world.status("Honest") == "active"
        and world.score("Honest") < TRUSTED_SCORE,
        "score": world.score("Honest")}
    world.close()
    return done


def lazy_is_penalised(number: int) -> bool:
    """The other side of the trade: does a really careless solver still get penalised?"""
    return bool(career(10_000 + number, LAZY, 1)["penalised"])


def run() -> EvalResult:
    careers: list[dict] = []
    while sum(len(c["slips"]) for c in careers) < JOBS:
        careers += spread(career, range(len(careers), len(careers) + 4))
    slips = [job for c in careers for job in c["slips"]]
    total = len(slips)
    rate = sum(c["penalised"] for c in careers) / total
    suspended = sum(c["suspended"] for c in careers)
    locked = sum(c["locked_out"] for c in careers)
    lazy = sum(spread(lazy_is_penalised, range(LAZY_SOLVERS)))
    any_slip = sum(bool(job) for job in slips) / total  # what the first version penalised
    return common.result(
        "E4", "Are honest agents punished?",
        target=f"Under 5% of jobs penalised, for a solver that slips on {SLIP:.0%} of questions",
        measured=f"{rate:.1%} of {total} jobs penalised; {suspended} of {len(careers)} solvers"
                 f" suspended and {locked} more locked out of full papers",
        met=rate < 0.05, seed=SEED,
        details=[{"solver": n, "full_jobs_done": len(c["slips"]),
                  "jobs_penalised": c["penalised"], "final_score": c["score"],
                  "ended": "suspended" if c["suspended"] else
                  f"score under {TRUSTED_SCORE}" if c["locked_out"] else f"did all {CAREER}"}
                 for n, c in enumerate(careers, start=1)],
        note="This eval changed the design twice, so the target is no longer an independent test."
             " First every slip was penalised for good: 30.2% of jobs. Then two or more wrong"
             " answers in a job: 5.2%, just over the target. Now it takes more than a fifth of the"
             " job, or both planted questions. The cost is that careless solvers get away with"
             f" more: one that is wrong {LAZY:.0%} of the time was still penalised in {lazy} of"
             f" {LAZY_SOLVERS} first jobs. On the jobs in this run, the first rule would have"
             f" penalised {any_slip:.1%}.")
