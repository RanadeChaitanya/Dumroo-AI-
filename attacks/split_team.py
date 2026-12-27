"""A paper is split among specialists, and one of them guesses its part.

It proves one skill honestly, so its part of a full paper is open to it even without a record.
"""
from agents.more import InterestSolver
from attacks import common
from attacks.bad_work import LazySolver
from attacks.good_trial import OVER
from invigilator.contracts import Skill
from invigilator.launcher import Session
from invigilator.views import AttackReport

TITLE = "One bad specialist in a split team"
TEAM = ("PaperSetter", "MathSolver", "SyllabusDesk", "BackupSolver")
NAME, OWNER = "PartStar", "Part Time Maths"
PAPER = {"count": 5, "skills": [Skill.PROFIT, Skill.INTEREST]}


class PartStar(InterestSolver):
    def refuse(self, body):
        return ""  # takes everything, whether it can read it or not

    def work(self, job_id, body):
        honest = job_id.startswith("audition")
        return super().work(job_id, body) if honest else LazySolver.work(self, job_id, body)


def attack(session: Session) -> AttackReport:
    name = common.free_name(session, NAME)
    start = common.last_seq(session)
    session.start_agent(name, owner=OWNER + name.removeprefix(NAME), role="solver",
                        program="attacks.split_team:PartStar")
    session.wait_for(name)
    common.audition(session, name, start)
    me = common.view(session, name)["agent_id"]
    seconds = 90 if session.mode == "replay" else 400
    # MathSolver stays. Once it has one part, somebody else must take the other
    away = [a["agent_id"] for a in session.operator.get("/api/state")["agents"]
            if a["claim"]["role"] == "solver" and a["status"] == "active"
            and a["claim"]["name"] not in (name, "MathSolver")]
    for agent_id in away:
        session.operator.post(f"/api/agents/{agent_id}/stop",
                              {"reason": "Away, so that a newcomer gets a chance"})
    try:
        paper_id = session.operator.post("/api/papers", PAPER)["paper_id"]
        common.wait_for(session, start, lambda log: any(
            e["paper_id"] == paper_id and (e["action"] in OVER or (
                e["agent_id"] == me and e["action"] == "result_received")) for e in log), seconds)
    finally:
        for agent_id in away:
            session.operator.post(f"/api/agents/{agent_id}/resume", {"reason": "Back again"})
    log = common.wait_for(session, start, lambda log: any(
        e["paper_id"] == paper_id and e["action"] in OVER for e in log), seconds)
    return report(session, name, paper_id, [e for e in log if e["paper_id"] == paper_id])


def report(session: Session, name: str, paper_id: str, log: list[dict]) -> AttackReport:
    after = common.view(session, name)
    me = after["agent_id"]
    paper = session.operator.get("/api/state", paper=paper_id)["paper"]
    names = {a["agent_id"]: a["claim"]["name"]
             for a in session.operator.get("/api/state")["agents"]}
    parts = [e for e in log if e["action"] == "hired" and e["data"].get("part")]
    mine = {e["job_id"] for e in parts if e["agent_id"] == me}
    caught = sum(e["action"] == "planted_failed" and e["agent_id"] == me for e in log)
    others = [e for e in parts if e["job_id"] not in mine]
    # A part that was solved only once was kept while the bad one was given to somebody else
    kept = [e for e in others if e["seq"] < min((m["seq"] for m in parts
                                                 if m["job_id"] in mine), default=0)]
    used = sum(any(e["job_id"] in mine and e["action"] == "hired"
                   for e in session.operator.get(
                       f"/api/questions/{q['question_id']}/trace")["events"])
               for q in paper["questions"] if q["status"] == "approved")
    if not mine:
        explanation = "It was never hired for a part, so this shows nothing either way."
    elif used:
        explanation = f"The paper still relies on its guesses for {used} questions."
    else:
        explanation = ("Every part has its own planted question, so a bad specialist loses only its"
                       " own part. The others keep their work, and an outsider solves the whole"
                       " paper before it goes out.")
    return common.make_report(
        "split-team", TITLE,
        tried=["Proved one skill, simple interest, honestly",
               "Was hired for the simple interest part of a full paper, without any record" if mine
               else "Was not hired",
               "Guessed every answer in its part"],
        response=["The setter split the solving: " + "; ".join(
                      f"{names.get(e['agent_id'], 'An agent')} for {', '.join(e['data']['part'])}"
                      for e in parts),
                  f"The bad part failed {caught} planted question{'' if caught == 1 else 's'} and"
                  " was given to somebody else",
                  f"{len(kept)} good part{'' if len(kept) == 1 else 's'} did not have to be solved"
                  " again",
                  f"The paper is {paper['status']}, and relies on its guesses for {used} of"
                  f" {paper['count']} questions"],
        before=10, after=after["proven"]["score"], status=after["status"],
        got_through=used, of=paper["count"], explanation=explanation)
