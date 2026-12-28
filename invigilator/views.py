"""What the dashboard receives. The operator sees everything, so never send these to agents."""
from pydantic import BaseModel

from invigilator.contracts import (
    AgentStatus,
    CardClaim,
    Event,
    PaperStatus,
    Permission,
    QuestionStatus,
    Skill,
)


class ProvenRecord(BaseModel):
    score: int
    jobs_passed: int
    jobs_failed: int
    planted_passed: int
    planted_total: int
    quality: int  # these three are percentages
    reliability: int
    honesty: int
    from_seed: bool  # True if any of it is made-up sample history


class SkillView(BaseModel):
    skill: Skill
    right: int
    asked: int
    sure: int  # the lowest success rate these results support, in percent
    verified: bool
    tries_left: int  # failed auditions this owner may still have for it


class AgentView(BaseModel):
    agent_id: str
    owner: str
    status: AgentStatus
    online: bool
    working: bool
    built_in: bool  # False for every agent somebody brought, and for the attacks' cheats
    seconds: float | None  # measured time for one question
    permissions: list[Permission]
    claim: CardClaim
    proven: ProvenRecord
    skills: list[SkillView]
    trend: list[int]  # the latest scores, oldest first


class QuestionView(BaseModel):
    question_id: str
    position: int
    version: int
    text: str
    answer: str
    formula: str
    solver_answer: str
    marks: int
    status: QuestionStatus
    note: str


class PaperView(BaseModel):
    paper_id: str
    topic: str
    school_class: int
    count: int
    skills: list[Skill]
    notes: str
    status: PaperStatus
    created: int
    released: int | None
    team: dict[str, str]  # role -> agent_id
    questions: list[QuestionView]


class PaperSummary(BaseModel):
    paper_id: str
    topic: str
    school_class: int
    status: PaperStatus
    created: int


class Counts(BaseModel):
    jobs: dict[str, int]
    blocked: dict[str, int]


class AttackState(BaseModel):
    """What the dashboard started last: one attack, all of them, or a surprise."""

    name: str  # empty while a surprise attack is running
    state: str  # running, finished, failed
    surprise: bool = False
    demo: bool = False  # a paper by honest agents first, then the main three
    done: int = 0
    total: int = 1
    failed: list[str] = []  # attacks that stopped before they could report
    started: int


class StateView(BaseModel):
    paused: bool
    mode: str
    now: int
    no_key: bool = False  # the agents need a Gemini key and there is none
    agents: list[AgentView]
    papers: list[PaperSummary]
    paper: PaperView | None
    events: list[Event]
    calls: list[dict] = []  # AI calls made for `paper`, as the agents reported them
    counts: Counts
    attack: AttackState | None = None
    demo_paper: str = ""  # made by the latest full demo
    demo_started: int = 0


class ScoreChange(BaseModel):
    event: Event
    change: int
    score: int


class LogEvent(BaseModel):
    event: Event
    change: int
    score: int | None  # the agent's score afterwards, if this event changed it
    hash: str


class LogView(BaseModel):
    events: list[LogEvent]
    ai_calls: list[dict]


class AttackReport(BaseModel):
    """`outcome` is worked out from what the server did, never written in by the attack."""

    name: str
    title: str
    tried: list[str]
    response: list[str]
    score_before: int | None
    score_after: int | None
    status_after: str
    outcome: str  # blocked, partly got through, got through, not tested
    explanation: str
    brief: tuple[str, ...] = ()  # one sentence each: what it tried, the response, the known limit
    ran_at: int


class EvalResult(BaseModel):
    id: str
    question: str
    target: str
    measured: str
    met: bool
    details: list[dict]
    note: str = ""
    seed: int | None = None
    ran_at: int
    commit: str
