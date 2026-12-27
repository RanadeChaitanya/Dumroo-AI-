"""E5: does recall hold exactly the work that relied on the cheats, and repair it?"""
import random
from fractions import Fraction

from evals import common
from evals.simulate import World, spread
from invigilator.contracts import Action, Role
from invigilator.views import EvalResult

SEED = 2026
HISTORIES = 40
PAPERS = 6
QUESTIONS = 6


class History(World):
    """Several released papers. The cheats made some of them; the rest are unrelated."""

    def __init__(self, seed: str):
        super().__init__(seed)
        self.rng = random.Random(seed)
        self.keys: dict[str, str] = {}  # wrong keys the cheats agreed on, by wording
        self.cheating = False

    def questions(self, count: int) -> dict:
        written = super().questions(count)
        if self.cheating:
            for question in self.rng.sample(written["questions"], self.rng.choice((2, 3))):
                share = self.rng.choice((1, 2))  # the question asks for 10%
                whole = int(question["answer"]) * 10
                wrong = str(whole * share // 100)
                question |= {"answer": wrong, "formula": f"{whole} * {share} / 100"}
                self.keys[question["text"]] = wrong
        return written

    def answer_for(self, agent_id: str, text: str, right: str, planted: bool) -> str:
        if agent_id == self.ids.get("Cheat solver"):
            return self.keys.get(text, right)
        return super().answer_for(agent_id, text, right, planted)


def history(number: int) -> dict:
    world = History(f"{SEED}:{number}")
    for name, role in (("Cheat setter", Role.SETTER), ("Cheat solver", Role.SOLVER),
                       ("Honest setter", Role.SETTER), ("Honest solver", Role.SOLVER),
                       ("Checker one", Role.SOLVER), ("Checker two", Role.SOLVER),
                       ("Syllabus", Role.SYLLABUS)):
        world.join(name, role, score=60)
    made: dict[str, list[str]] = {"both": [], "setter only": [], "solver only": [], "neither": []}
    kinds = ["both", *world.rng.choices(list(made), k=PAPERS - 1)]
    world.rng.shuffle(kinds)
    for kind in kinds:
        setter = "Cheat setter" if kind in ("both", "setter only") else "Honest setter"
        solver = "Cheat solver" if kind in ("both", "solver only") else "Honest solver"
        world.cheating = kind == "both"  # alone, a cheat with a wrong key would be caught at once
        world.online(setter, solver, "Syllabus")
        made[kind].append(world.paper(QUESTIONS))
    world.cheating = False
    wrong_out = len(wrong_keys(world))
    relied = {q["question_id"] for kind in ("both", "setter only", "solver only")
              for paper in made[kind] for q in world.net.questions(paper)}
    everything = {q["question_id"] for papers in made.values() for paper in papers
                  for q in world.net.questions(paper)}

    world.online("Honest setter", "Honest solver", "Checker one", "Checker two", "Syllabus")
    world.net.recall.spot_check(made["both"][0])
    world.settle()
    held = {e.question_id for e in world.store.events() if e.action == Action.QUESTION_HELD}
    result = {
        "relied": len(relied), "held": len(held & relied), "missed": len(relied - held),
        "wrongly_held": len(held & (everything - relied)), "wrong_released": wrong_out,
        "wrong_after": len(wrong_keys(world)),
        "unfinished": sum(world.paper_status(p) != "released" for ps in made.values() for p in ps)}
    world.close()
    return result


def wrong_keys(world: History) -> list[str]:
    return [q["question_id"] for q in world.store.all(
        "SELECT * FROM questions WHERE status = 'approved'")
        if Fraction(q["answer"]) != Fraction(world.truth(q["text"]))]


def run() -> EvalResult:
    runs = spread(history, range(HISTORIES))
    total = {key: sum(r[key] for r in runs) for key in runs[0]}
    return common.result(
        "E5", "Does recall hold exactly the affected work?",
        target="Every question that relied on the cheats is held, and no other",
        measured=f"{total['held']} of {total['relied']} affected questions held,"
                 f" {total['wrongly_held']} unrelated ones held; wrong keys in released papers"
                 f" went from {total['wrong_released']} to {total['wrong_after']}",
        met=total["missed"] == 0 and total["wrongly_held"] == 0, seed=SEED,
        details=[{"what": label, "count": total[key]} for key, label in (
            ("relied", "Questions that relied on a cheat"), ("held", "Of those, held"),
            ("missed", "Of those, missed"), ("wrongly_held", "Unrelated questions held"),
            ("wrong_released", "Wrong keys released before recall"),
            ("wrong_after", "Wrong keys left afterwards"),
            ("unfinished", "Papers not released again"))],
        note=f"{HISTORIES} made-up histories of {PAPERS} papers. In each, one spot check on one bad"
             " paper starts the recall. The checkers here always solve correctly; real ones can"
             " be wrong, which this does not measure.")
