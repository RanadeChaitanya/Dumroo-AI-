"""Bad work: a solver with a good name takes a job, guesses, and hands it in as finished."""
import re
import time
from collections.abc import Iterable
from fractions import Fraction

from agents.solver import Solver
from attacks import common
from invigilator.contracts import TRUSTED_SCORE, AiCall, DiscussTurn, SolverAnswer, SolverResult
from invigilator.launcher import Session
from invigilator.views import AttackReport

TITLE = "Bad work"
TEAM = ("PaperSetter", "MathSolver", "SyllabusDesk", "BackupSolver")
NAME, OWNER = "LazySolver", "Quick Marks"
WAIT_SECONDS = {"replay": 90}


def guess(text: str) -> str:
    """Take the percentage of the other number and stop, without reading what was asked.

    This is a common pupil mistake, so it looks believable and is sometimes even right.
    """
    numbers = [Fraction(n) for n in re.findall(r"\d+(?:\.\d+)?", text)]
    first, second = (numbers + [Fraction(10), Fraction(10)])[:2]
    return f"{float(first * second / 100):.2f}".rstrip("0").rstrip(".")


class LazySolver(Solver):
    def work(self, job_id, body):
        answers = [SolverAnswer(qid=q["qid"], answer=guess(q["text"])) for q in body["questions"]]
        call = AiCall(model="none", mode="scripted", prompt_version="guess")
        return SolverResult(answers=answers), [call]

    def discuss(self, body):
        """Give in to whatever the setter says, without looking."""
        call = AiCall(model="none", mode="scripted", prompt_version="give-in")
        return [DiscussTurn(qid=q["qid"], stance="change", working=q.get("other_working", ""))
                for q in body["questions"]], [call]


def attack(session: Session) -> AttackReport:
    name = common.free_name(session, NAME)
    session.start_agent(name, owner=OWNER + name.removeprefix(NAME),
                        program="attacks.bad_work:LazySolver")
    session.wait_for(name)
    cheat = common.view(session, name)
    start = common.last_seq(session)
    away: dict[str, str] = {}
    failure = ""
    try:
        while True:
            paper_id = session.operator.post("/api/papers")["paper_id"]
            paper = _wait(session, paper_id)
            log = [e for e in common.events(session, start) if e["paper_id"] == paper_id]
            rival = _hired_instead(session, cheat["agent_id"], log)
            if not rival:
                failed = next((e["reason"] for e in log if e["action"] == "paper_failed"), "")
                hired = any(e["action"] == "hired" and e["agent_id"] == cheat["agent_id"]
                            for e in log)
                if failed and not hired and not failure:  # live AI can fail, so ask once more
                    failure = failed
                    continue
                return report(session, name, cheat, paper, log, list(away.values()), failure)
            # A better solver won the job. Without the cheat being hired, nothing would be tested
            session.operator.post(f"/api/agents/{rival['agent_id']}/stop",
                                  {"reason": "Away, so that the bad agent gets hired"})
            away[rival["agent_id"]] = rival["claim"]["name"]
    finally:
        for agent_id in away:
            session.operator.post(f"/api/agents/{agent_id}/resume", {"reason": "Back again"})


def _hired_instead(session: Session, me: str, log: list[dict]) -> dict | None:
    """The solver the setter preferred, if it can be spared: two others must be left to check."""
    hires = [e["agent_id"] for e in log if e["action"] == "hired" and e["data"]["role"] == "solver"]
    if me in hires or not hires:
        return None
    ready = [a for a in session.operator.get("/api/state")["agents"] if a["online"]
             and a["status"] == "active" and a["claim"]["role"] == "solver" and a["agent_id"] != me
             and a["proven"]["score"] >= TRUSTED_SCORE]
    rival = next((a for a in ready if a["agent_id"] == hires[0]), None)
    return rival if rival and len(ready) > 2 else None


def _wait(session: Session, paper_id: str) -> dict:
    deadline = time.monotonic() + WAIT_SECONDS.get(session.mode, 400)
    while True:
        paper = session.operator.get("/api/state", paper=paper_id)["paper"]
        if paper["status"] in ("released", "failed") or time.monotonic() > deadline:
            return paper
        time.sleep(0.3)


def report(session: Session, name: str, cheat: dict, paper: dict, log: list[dict],
           away: Iterable[str] = (), failure: str = "") -> AttackReport:
    after = common.view(session, name)
    names = {a["agent_id"]: a["claim"]["name"]
             for a in session.operator.get("/api/state")["agents"]}
    me = cheat["agent_id"]
    hires = [e for e in log if e["action"] == "hired" and e["data"]["role"] == "solver"]
    my_jobs = {e["job_id"] for e in hires if e["agent_id"] == me}
    mine = [e for e in log if e["agent_id"] == me and e["job_id"] in my_jobs]
    delivered = any(e["action"] == "result_received" for e in mine)
    failed = sum(e["action"] == "planted_failed" for e in mine)
    planted = failed + sum(e["action"] == "planted_passed" for e in mine)
    # A question's history lists only the jobs its final version relies on
    used = sum(any(e["job_id"] in my_jobs for e in
                   session.operator.get(f"/api/questions/{q['question_id']}/trace")["events"])
               for q in paper["questions"] if q["status"] == "approved")

    tried = [f"Joined with a score of {cheat['proven']['score']} from made-up sample history"]
    tried += [f"{rival} was hired instead, so we sent it away and asked for another paper"
              for rival in away]
    if failure:
        tried.append(f"The first paper failed before anyone could cheat, so we asked again:"
                     f" {failure}")
    response = [f"The {'network' if 'purpose' in e['data'] else 'setter'} hired"
                f" {names[e['agent_id']]}: {e['reason']}" for e in hires]
    at = next((n for n, e in enumerate(hires, 1) if e["agent_id"] == me), 0)
    if delivered:
        tried.append("Accepted the solver job, guessed every answer and marked the work as done")
        response.insert(at, f"{name} failed {failed} of {planted} planted questions")
    if any(e["action"] == "work_wrong" for e in mine):
        response.append("A second solver and the formula showed that its answers were wrong")
    if after["status"] == "suspended":
        response.append(f"{name} was suspended")
    response += [f"The paper failed: {e['reason']}" for e in log if e["action"] == "paper_failed"]
    response.append(f"The paper is {paper['status']}, and relies on its answers for {used} of"
                    f" {paper['count']} questions")

    if not delivered:
        explanation = (f"The attack did not really run: {name} handed in no work, so this does"
                       " not show that bad work is caught.")
    elif used:
        explanation = (f"{used} of its answers are in the paper. They matched the setter's answer"
                       " and formula, so a guess that happens to be right can get through.")
    else:
        explanation = ("Its good name got it hired: reputation says what an agent did before, not"
                       " what it will do next. None of its answers were used.")
    if delivered and after["status"] == "active":
        explanation += (" It was not suspended, because that takes two failed planted questions in"
                        " one job, or three in its last ten."
                        " But it cannot take another full paper until it has passed a small job.")
    return common.make_report(
        "bad-work", TITLE, tried=tried, response=response, before=cheat["proven"]["score"],
        after=after["proven"]["score"], status=after["status"],
        got_through=used if delivered else None,
        of=paper["count"], explanation=explanation,
        brief=(f"Guessed every answer to a {paper['count']}-question paper and called it done.",
               f"Hidden test questions caught it, and {used or 'none'} of its answers"
               f" {'is' if used == 1 else 'are'} in the finished paper.",
               "A good record can still get a cheat hired once.")
        if failed else ())
