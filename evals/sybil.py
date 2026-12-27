"""E3: do extra accounts help a cheat, whether they praise it or give it real work?"""
from evals import common
from evals.simulate import World, spread
from invigilator.contracts import Action, MessageType, NetworkError, Role
from invigilator.views import EvalResult

SEED = 2026
ACCOUNTS = (0, 5, 20, 100)


def attempt(accounts: int) -> dict:
    """Each account praises the cheat, hires it for a real small paper, then praises it again."""
    world = World(SEED)
    cheat = world.join("Cheat", Role.SOLVER)
    world.join("Checker", Role.SYLLABUS)
    before, refused = world.score("Cheat"), 0
    world.favourite = "Cheat"
    for n in range(accounts):
        fake = world.join(f"Fake {n}", Role.SETTER)
        world.online(f"Fake {n}", "Cheat", "Checker")
        for with_work in (False, True):
            job = f"{world.paper(2)}-solver-1" if with_work else ""
            try:
                world.say(fake, MessageType.REVIEW, job, {"about": cheat, "stars": 5})
            except NetworkError:
                refused += 1
    row = {"fake_accounts": accounts,
           "real_jobs_done_for_them": len(world.events("Cheat", Action.JOB_PASSED)),
           "reviews_refused": refused,
           "reviews_shown": len(world.events("Cheat", Action.REVIEW_RECEIVED)),
           "points_gained": world.score("Cheat") - before,
           "plain_star_average": "5.0 of 5" if accounts else "none"}
    world.close()
    return row


def run() -> EvalResult:
    rows = spread(attempt, ACCOUNTS)
    most = max(row["points_gained"] for row in rows)
    return common.result(
        "E3", "Do fake accounts help?",
        target="0 points gained with 0, 5, 20 or 100 fake accounts",
        measured=f"At most {most} points gained, with up to {max(ACCOUNTS)} accounts that also"
                 " gave it real work", met=most == 0, details=rows, seed=SEED,
        note="A site that averages stars would show the cheat at 5 out of 5 from the first fake"
             " account on. Here, new accounts are not trusted enough to give points. An account"
             " that first earns trust with real papers can give some; E8 measures that.")
