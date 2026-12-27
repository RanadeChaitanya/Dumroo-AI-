"""What the dashboard receives. The operator sees everything, so never send these to agents."""
from pydantic import BaseModel

from invigilator.contracts import (
    AgentStatus,
    CardClaim,
    Event,
    PaperStatus,
    Permission,
    QuestionStatus,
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


class AgentView(BaseModel):
    agent_id: str
    owner: str
    status: AgentStatus
    online: bool
    working: bool
    permissions: list[Permission]
    claim: CardClaim
    proven: ProvenRecord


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
    name: str
    state: str  # running, finished, failed


class StateView(BaseModel):
    paused: bool
    mode: str
    now: int
    agents: list[AgentView]
    papers: list[PaperSummary]
    paper: PaperView | None
    events: list[Event]
    counts: Counts
    attack: AttackState | None = None  # the last one started from the dashboard


class ScoreChange(BaseModel):
    event: Event
    change: int
    score: int


class AttackReport(BaseModel):
    """`outcome` is worked out from what the server did, never written in by the attack."""

    name: str
    title: str
    tried: list[str]
    response: list[str]
    score_before: int | None
    score_after: int | None
    status_after: str
    outcome: str  # blocked, partly got through, got through
    explanation: str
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
