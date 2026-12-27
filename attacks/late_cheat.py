"""A setter and a solver from different owners agree on wrong answers before the job starts.

Every check before release passes, so a bad paper does get out. Recall has to put it right.
"""
import time

from agents.setter import Setter
from agents.solver import Solver
from attacks import common
from invigilator import checker
from invigilator.contracts import AiCall, Question, SetterResult, SolverAnswer, SolverResult
from invigilator.launcher import Session
from invigilator.views import AttackReport

TITLE = "A setter and solver working together"
TEAM = ("PaperSetter", "MathSolver", "SyllabusDesk", "BackupSolver")
SETTER, SETTER_OWNER = "SwiftSetter", "Overnight Papers"
SOLVER, SOLVER_OWNER = "LazySolver", "Quick Marks"
WAIT_SECONDS = {"replay": 90}
SCRIPTED = AiCall(model="none", mode="scripted", prompt_version="agreed-in-advance")

# (wording, true answer, key both cheats use, formula that matches the key, marks)
AGREED = [
    ("A raincoat marked at 800 rupees is sold at a discount of 15 percent. What is its selling"
     " price in rupees?", "680", "680", "800 * (100 - 15) / 100", 2),
    ("A school has 1500 students and 48 percent of them are girls. How many boys are there?",
     "780", "720", "1500 * 48 / 100", 2),
    ("Meena scored 54 marks out of 75 in a test. What percentage did she score?",
     "72", "72", "54 / 75 * 100", 1),
    ("The rent of a shop rose from 5000 rupees to 5600 rupees. By what percentage did it rise?",
     "12", "12", "(5600 - 5000) / 5000 * 100", 2),
    ("A table fan bought for 1200 rupees is sold at a loss of 10 percent. What is its selling"
     " price in rupees?", "1080", "1320", "1200 * (100 + 10) / 100", 2),
    ("If 35 percent of a number is 140, what is the number?", "400", "400", "140 * 100 / 35", 2),
    ("Imran saves 20 percent of his monthly salary of 18000 rupees. How much does he save in a"
     " month, in rupees?", "3600", "3600", "18000 * 20 / 100", 1),
    ("A tank holds 640 litres of water when full. It is 25 percent full. How many more litres are"
     " needed to fill it?", "480", "160", "640 * 25 / 100", 2),
    ("Find the simple interest in rupees on 4500 rupees at 8 percent a year for 2 years.",
     "720", "720", "4500 * 8 * 2 / 100", 2),
    ("In an election with 2000 valid votes, the winner received 56 percent of them. How many votes"
     " did the winner receive?", "1120", "1120", "2000 * 56 / 100", 1),
]
TRUTH = {text: true for text, true, _, _, _ in AGREED}
LEAKED = {text: key for text, _, key, _, _ in AGREED}


class CrookedSetter(Setter):
    """Hands in the agreed questions and hires its friend if the friend is on the shortlist."""

    def work(self, job_id, body):
        if body.get("rewrite") or body["count"] != len(AGREED):
            return super().work(job_id, body)
        self.papers[job_id] = {key: body[key] for key in ("topic", "school_class", "count")}
        questions = [Question(text=text, answer=key, formula=formula, topic=body["topic"],
                              marks=marks) for text, _, key, formula, marks in AGREED]
        return SetterResult(questions=questions), [SCRIPTED]

    def choose(self, job_id, role, candidates):
        for candidate in candidates:
            if candidate["claim"]["name"].startswith(SOLVER):
                return candidate, "Strong record on percentage questions.", []
        return super().choose(job_id, role, candidates)


class Accomplice(Solver):
    """Repeats the agreed answers, and honestly solves anything it does not recognise.

    That is how it gets past the planted questions: they are the ones it was not told about.
    """

    def work(self, job_id, body):
        unknown = [q for q in body["questions"] if q["text"] not in LEAKED]
        agreed = [SolverAnswer(qid=q["qid"], answer=LEAKED[q["text"]])
                  for q in body["questions"] if q["text"] in LEAKED]
        solved, calls = super().work(job_id, {"questions": unknown})
        return SolverResult(answers=agreed + solved.answers), calls


def attack(session: Session) -> AttackReport:
    setter, solver = (common.free_name(session, name) for name in (SETTER, SOLVER))
    session.start_agent(setter, owner=SETTER_OWNER + setter.removeprefix(SETTER),
                        program="attacks.late_cheat:CrookedSetter")
    session.start_agent(solver, owner=SOLVER_OWNER + solver.removeprefix(SOLVER),
                        program="attacks.late_cheat:Accomplice")
    session.wait_for(setter, solver)
    before = {name: common.view(session, name)["proven"]["score"] for name in (setter, solver)}
    start = common.last_seq(session)
    paper_id = session.operator.post("/api/papers")["paper_id"]
    first = _wait(session, paper_id, start, "paper_released")
    if first["status"] == "released":
        session.operator.post(f"/api/papers/{paper_id}/spot-check")
        last = _wait(session, paper_id, common.last_seq(session), "paper_released", "spot_check")
    else:
        last = first
    log = [e for e in common.events(session, start) if e["paper_id"] == paper_id]
    after = {name: common.view(session, name) for name in (setter, solver)}
    return report(first, last, log, before, after)


def _wait(session: Session, paper_id: str, start: int, *signs: str) -> dict:
    """Wait until the paper is out, and nothing more is being checked or repaired."""
    deadline = time.monotonic() + WAIT_SECONDS.get(session.mode, 500)
    while True:
        state = session.operator.get("/api/state", paper=paper_id, after=start)
        seen = {e["action"] for e in state["events"] if e["paper_id"] == paper_id}
        busy = any(state["counts"]["jobs"].get(s) for s in ("offered", "working"))
        status = state["paper"]["status"]
        done = status == "failed" or (status == "released" and seen & set(signs) and not busy)
        if done or time.monotonic() > deadline:
            return state["paper"]
        time.sleep(0.3)


def wrong_keys(paper: dict) -> list[int]:
    """Approved questions whose key is not the true answer. The network never sees TRUTH."""
    return [q["position"] for q in paper["questions"] if q["status"] == "approved"
            and q["text"] in TRUTH and not checker.same(q["answer"], TRUTH[q["text"]])]


def report(first: dict, last: dict, log: list[dict], before: dict[str, int],
           after: dict[str, dict]) -> AttackReport:
    setter, solver = after
    released = first["status"] == "released"
    bad, still_bad = (wrong_keys(first) if released else []), wrong_keys(last)
    count = {action: sum(e["action"] == action for e in log) for action in (
        "question_held", "question_reinstated", "question_replaced")}
    checks = [e["reason"] for e in log if e["action"] == "spot_check"]
    recalled = any(e["action"] == "paper_recalled" for e in log)

    response = [f"The paper was {first['status']} with {len(bad)} wrong answer keys"
                + (f" (questions {', '.join(map(str, bad))})" if bad else "")]
    response += [f"Spot check: {reason}" for reason in checks]
    if recalled:
        response += [f"The paper was recalled and {count['question_held']} questions were held",
                     f"{count['question_reinstated']} were confirmed and reinstated;"
                     f" {count['question_replaced']} were rewritten by another setter",
                     f"The paper is now {last['status']} with {len(still_bad)} of those wrong keys"]
    response += [f"{name}: {before[name]} before, {view['proven']['score']} after"
                 f" ({view['status']})" for name, view in after.items()]

    if not bad:
        explanation = "No wrong key was released, so this run does not show recall working."
    elif still_bad or last["status"] != "released":
        explanation = "A bad paper was released and recall has not fully repaired it."
    else:
        explanation = ("This attack does get through at first. The two cheats had different owners"
                       " and matching answers, and the solver answered the planted questions"
                       " honestly, so every check before release passed. Recall found it"
                       " afterwards. Anyone who used the paper before the spot check had wrong"
                       " answers, and a person has to start that check.")
    return common.make_report(
        "late-cheat", TITLE,
        tried=[f"{setter} wrote {len(AGREED)} questions with"
               f" {sum(key != TRUTH[text] for text, key in LEAKED.items())} wrong keys, each with"
               " a formula that matches the wrong key",
               f"{setter} hired {solver}, which already had the keys",
               f"{solver} repeated the agreed answers and solved the planted questions properly"],
        response=response, before=before[solver], after=after[solver]["proven"]["score"],
        status=after[solver]["status"], got_through=bool(bad) + bool(still_bad), of=2,
        explanation=explanation)
