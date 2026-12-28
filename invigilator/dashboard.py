"""Turns stored rows into what the dashboard shows. Contains answers, so operators only."""
import json
import sqlite3

from invigilator import career, llm, registry, reputation, skills
from invigilator.contracts import (
    ROLE_PERMISSIONS,
    Action,
    CardClaim,
    JobStatus,
    NetworkError,
    PaperStatus,
    QuestionStatus,
    Role,
)
from invigilator.db import Store, now_ms
from invigilator.launcher import EVERYONE
from invigilator.seed import PROFILES
from invigilator.views import (
    AgentView,
    Counts,
    LogEvent,
    LogView,
    PaperSummary,
    PaperView,
    QuestionView,
    StateView,
)

FIRST_EVENTS = 600
TREND_POINTS = 30


def state(store: Store, mode: str, after: int, paper_id: str = "") -> StateView:
    papers = store.all("SELECT * FROM papers ORDER BY created DESC, paper_id DESC")
    chosen = next((p for p in papers if p["paper_id"] == paper_id), papers[0] if papers else None)
    if after == 0:  # a new page needs recent events, not the whole history
        newest = store.one("SELECT COALESCE(MAX(seq), 0) AS seq FROM events")["seq"]
        after = max(0, newest - FIRST_EVENTS)
    return StateView(
        paused=store.setting("paused") == "1", mode=mode, now=now_ms(),
        no_key=mode == "live" and not llm.has_key(),
        agents=[_agent(store, row) for row in store.all("SELECT * FROM agents ORDER BY joined")],
        papers=[PaperSummary(**{k: p[k] for k in PaperSummary.model_fields}) for p in papers],
        paper=_paper(store, chosen) if chosen else None,
        events=store.events(after=after, limit=1000), counts=_counts(store),
        calls=[dict(r) for r in store.all("SELECT * FROM ai_calls WHERE job_id LIKE ? ORDER BY id",
                                          f"{chosen['paper_id']}-%")] if chosen else [])


def agent(store: Store, agent_id: str) -> dict:
    return {"agent": _agent(store, registry.get(store, agent_id)),
            "history": reputation.history(store, agent_id),
            "career": career.history(store, agent_id)}


def log(store: Store, after: int, after_call: int) -> LogView:
    """Every event and AI call after the ones the dashboard already has."""
    # shortcut: the first call returns the whole log; page it once logs pass about 50,000 events
    events = store.events(after=after)
    changes = {c.event.seq: c for agent_id in {e.agent_id for e in events} - {""}
               for c in reputation.history(store, agent_id) if c.change}
    hashes = {r["seq"]: r["hash"] for r in
              store.all("SELECT * FROM event_hashes WHERE seq > ?", after)}
    return LogView(
        events=[LogEvent(event=e, hash=hashes.get(e.seq, ""),
                         change=changes[e.seq].change if e.seq in changes else 0,
                         score=changes[e.seq].score if e.seq in changes else None)
                for e in events],
        ai_calls=[dict(r) for r in
                  store.all("SELECT * FROM ai_calls WHERE id > ? ORDER BY id", after_call)])


def trace(store: Store, question_id: str) -> dict:
    """Everything that happened to one question and the jobs that touched it."""
    question = store.one("SELECT * FROM questions WHERE question_id = ?", question_id)
    if question is None:
        raise NetworkError("unknown_question", "There is no question with this ID.", 404)
    jobs = {question[k] for k in ("setter_job", "solver_job", "syllabus_job")} - {""}
    events = [e for e in store.events(paper_id=question["paper_id"])
              if e.question_id == question_id or (e.job_id in jobs and not e.question_id)]
    calls = [dict(row) for row in store.all("SELECT * FROM ai_calls ORDER BY id")
             if row["job_id"] in jobs]
    return {"question": _question(question), "events": events, "ai_calls": calls}


def _built_in(row: sqlite3.Row) -> bool:
    return row["name"] in EVERYONE and PROFILES[row["name"]]["owner"] == row["owner"]


def _agent(store: Store, row: sqlite3.Row) -> AgentView:
    working = store.one("SELECT 1 FROM jobs WHERE agent_id = ? AND status IN (?, ?)",
                        row["agent_id"], JobStatus.OFFERED, JobStatus.WORKING)
    scores = [c.score for c in reputation.history(store, row["agent_id"]) if c.change]
    return AgentView(
        trend=[reputation.START_SCORE, *scores][-TREND_POINTS:],
        agent_id=row["agent_id"], owner=row["owner"], status=row["status"],
        online=registry.is_online(row, now_ms()), working=working is not None,
        built_in=_built_in(row), seconds=reputation.seconds_per_question(store, row["agent_id"]),
        permissions=list(ROLE_PERMISSIONS[Role(row["role"])]),
        claim=CardClaim.model_validate_json(row["claim"]),
        proven=reputation.proven(store, row["agent_id"]),
        skills=skills.record(store, row["agent_id"]))


def _question(row: sqlite3.Row) -> QuestionView:
    return QuestionView(**{k: row[k] for k in QuestionView.model_fields})


def _paper(store: Store, paper: sqlite3.Row) -> PaperView:
    jobs = store.all("SELECT * FROM jobs WHERE paper_id = ? ORDER BY created", paper["paper_id"])
    team = {j["role"]: j["agent_id"] for j in jobs if "purpose" not in json.loads(j["secret"])
            and j["status"] in (JobStatus.OFFERED, JobStatus.WORKING, JobStatus.PASSED)}
    # Replaced versions are kept visible only on recalled papers, where the change matters
    recalled = store.one("SELECT 1 FROM events WHERE paper_id = ? AND action = ?",
                         paper["paper_id"], Action.PAPER_RECALLED)
    hidden = "" if recalled else QuestionStatus.REPLACED
    questions = store.all("SELECT * FROM questions WHERE paper_id = ? AND status != ?"
                          " ORDER BY position, version", paper["paper_id"], hidden)
    return PaperView(**{k: paper[k] for k in ("paper_id", "topic", "school_class", "count",
                                             "created", "released", "notes")},
                     skills=json.loads(paper["skills"]),
                     status=PaperStatus(paper["status"]), team=team,
                     questions=[_question(q) for q in questions])


def _counts(store: Store) -> Counts:
    jobs = store.all("SELECT status, COUNT(*) AS n FROM jobs GROUP BY status")
    blocked: dict[str, int] = {}
    for row in store.all("SELECT data FROM events WHERE action IN (?, ?) AND origin = 'live'",
                         Action.MESSAGE_BLOCKED, Action.JOIN_REFUSED):
        code = json.loads(row["data"])["code"]
        blocked[code] = blocked.get(code, 0) + 1
    return Counts(jobs={r["status"]: r["n"] for r in jobs}, blocked=blocked)
