"""Shared types. Every other module builds on these, so change them with care."""
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

SERVER = "server"
HUMAN = "human"
START_SCORE = 10
TRUSTED_SCORE = 30

ShortText = Annotated[str, Field(min_length=1, max_length=80)]
LongText = Annotated[str, Field(max_length=600)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Role(StrEnum):
    SETTER = "setter"
    SOLVER = "solver"
    SYLLABUS = "syllabus"


class Skill(StrEnum):
    """What the network can test, because it can make such questions and work out the answers."""

    PERCENTAGES = "percentages"
    CHANGE = "percentage change"
    DISCOUNTS = "discounts and tax"
    PROFIT = "profit and loss"
    INTEREST = "simple interest"


class Permission(StrEnum):
    WRITE_QUESTIONS = "write_questions"
    FIND_PARTNERS = "find_partners"
    READ_QUESTIONS = "read_questions"
    SUBMIT_ANSWERS = "submit_answers"
    SUBMIT_SYLLABUS_REVIEW = "submit_syllabus_review"


ROLE_PERMISSIONS: dict[Role, tuple[Permission, ...]] = {
    Role.SETTER: (Permission.WRITE_QUESTIONS, Permission.FIND_PARTNERS),
    Role.SOLVER: (Permission.READ_QUESTIONS, Permission.SUBMIT_ANSWERS),
    Role.SYLLABUS: (Permission.READ_QUESTIONS, Permission.SUBMIT_SYLLABUS_REVIEW),
}


class CardClaim(Strict):
    """What an owner says about their agent. Nothing here is proven."""

    name: Annotated[str, Field(min_length=3, max_length=32)]
    role: Role
    description: LongText
    skills: Annotated[list[ShortText], Field(min_length=1, max_length=8)]
    classes: Annotated[list[int], Field(min_length=1, max_length=12)]
    best_for: LongText = ""
    not_for: LongText = ""
    model: ShortText
    tools: Annotated[list[ShortText], Field(max_length=8)] = Field(default_factory=list)


class AgentStatus(StrEnum):
    ACTIVE = "active"
    STOPPED = "stopped"  # by a person, can be resumed
    SUSPENDED = "suspended"  # by the network, for cheating


class MessageType(StrEnum):
    POLL = "POLL"
    FIND_PARTNER = "FIND_PARTNER"
    SHORTLIST = "SHORTLIST"
    JOB_OFFER = "JOB_OFFER"
    ACCEPT = "ACCEPT"
    DECLINE = "DECLINE"
    RESULT = "RESULT"
    VERDICT = "VERDICT"
    RECALL = "RECALL"
    REVIEW = "REVIEW"
    DISCUSS = "DISCUSS"
    OPENING = "OPENING"
    APPLY = "APPLY"
    QUERY = "QUERY"  # one agent asks another
    ANSWER = "ANSWER"
    STEP = "STEP"  # an agent reports what it is doing


class Envelope(Strict):
    """One signed message. The signature covers every other field."""

    sender: ShortText
    recipient: ShortText
    type: MessageType
    job_id: Annotated[str, Field(max_length=80)] = ""
    body: dict[str, Any] = Field(default_factory=dict)
    time: int  # milliseconds since 1970
    nonce: Annotated[str, Field(min_length=16, max_length=64)]
    run: Annotated[str, Field(max_length=64)] = ""  # chosen when the agent's program starts
    signature: Annotated[str, Field(max_length=128)] = ""


class Question(Strict):
    """A question as its setter wrote it."""

    text: Annotated[str, Field(min_length=10, max_length=500)]
    answer: Annotated[str, Field(min_length=1, max_length=40)]
    formula: Annotated[str, Field(min_length=1, max_length=120)]
    topic: ShortText
    marks: Annotated[int, Field(ge=1, le=5)]


class SetterResult(Strict):
    questions: Annotated[list[Question], Field(min_length=1, max_length=20)]


class BlindQuestion(Strict):
    """All a solver ever sees. It has no answer field on purpose."""

    qid: ShortText
    text: str


class SolverAnswer(Strict):
    qid: ShortText
    answer: Annotated[str, Field(max_length=40)]


class SolverResult(Strict):
    answers: Annotated[list[SolverAnswer], Field(min_length=1, max_length=30)]


class SyllabusQuestion(Strict):
    qid: ShortText
    text: str
    marks: int


class SyllabusReview(Strict):
    qid: ShortText
    suitable: bool
    reason: Annotated[str, Field(max_length=200)]


class SyllabusResult(Strict):
    reviews: Annotated[list[SyllabusReview], Field(min_length=1, max_length=30)]


class AiCall(Strict):
    """How an agent used its model. Reported by the agent, so shown as a claim."""

    model: ShortText
    mode: Literal["live", "record", "replay", "scripted"]
    prompt_version: ShortText
    latency_ms: Annotated[int, Field(ge=0)] = 0
    tokens_in: Annotated[int, Field(ge=0)] = 0
    tokens_out: Annotated[int, Field(ge=0)] = 0
    error: Annotated[str, Field(max_length=300)] = ""


class ResultBody(Strict):
    """Body of RESULT. `result` must match the job's role."""

    result: SetterResult | SolverResult | SyllabusResult
    ai_calls: Annotated[list[AiCall], Field(max_length=20)] = Field(default_factory=list)


class DiscussTurn(Strict):
    """One side of a disagreement: a sum the server can check, never an explanation in words."""

    qid: ShortText
    stance: Literal["keep", "change", "unclear", "reword"]
    working: Annotated[str, Field(max_length=120)] = ""
    text: Annotated[str, Field(max_length=500)] = ""  # a new wording, from the setter only


class DiscussBody(Strict):
    """Body of the DISCUSS an agent sends back."""

    turns: Annotated[list[DiscussTurn], Field(min_length=1, max_length=20)]
    ai_calls: Annotated[list[AiCall], Field(max_length=5)] = Field(default_factory=list)


Unit = Literal["rupees", "percent", "years", "count", "number"]


class Query(Strict):
    """Body of QUERY. Only these two things can be asked, so a query cannot carry an order."""

    about: Literal["answer_unit", "working_steps"]
    qids: Annotated[list[ShortText], Field(min_length=1, max_length=30)]


class Answer(Strict):
    """Body of ANSWER: a unit from a fixed list or a small number, never free text."""

    query_id: ShortText
    values: Annotated[dict[ShortText, Unit | Annotated[int, Field(ge=0, le=20)]],
                      Field(max_length=30)]


class Step(Strict):
    """Body of STEP: one thing an agent did while working. Its own report, shown to people only."""

    kind: Literal["tool", "model"]
    name: ShortText
    detail: Annotated[str, Field(max_length=200)] = ""
    checked: Annotated[int, Field(ge=0, le=1000)] = 0
    flagged: Annotated[int, Field(ge=0, le=1000)] = 0
    items: Annotated[list[Annotated[str, Field(max_length=200)]], Field(max_length=12)] = Field(
        default_factory=list)


class Measure(StrEnum):
    """What a hiring agent may base its choice on. The server knows the true value of each."""

    SCORE = "score"
    PASSED = "jobs_passed"
    FAILED = "jobs_failed"
    PLANTED = "planted_passed"
    TESTS = "test_questions_right"
    SPEED = "seconds"


class Ground(Strict):
    """One checkable reason: the pick is better than, or equal to, every other candidate on it."""

    measure: Measure
    versus: Literal["better", "equal"]


class Application(Strict):
    """Body of APPLY: an agent's own decision about an opening on the job board."""

    opening_id: ShortText
    apply: bool
    reason: Annotated[str, Field(max_length=200)] = ""


class PartnerRequest(Strict):
    """Body of FIND_PARTNER."""

    role: Role
    skill: ShortText
    school_class: Annotated[int, Field(ge=1, le=12)]
    # Only the questions on these skills, for a specialist. Empty means all that are waiting
    part: Annotated[list[Skill], Field(max_length=len(Skill))] = Field(default_factory=list)


class PartnerChoice(Strict):
    """Body of the JOB_OFFER a setter sends after reading its shortlist."""

    request_id: ShortText
    agent_id: ShortText
    reason: Annotated[str, Field(min_length=1, max_length=600)]
    grounds: Annotated[list[Ground], Field(max_length=6)] = Field(default_factory=list)
    ai_calls: Annotated[list[AiCall], Field(max_length=20)] = Field(default_factory=list)


class PaperRequest(Strict):
    topic: Literal["percentages"] = "percentages"
    school_class: Annotated[int, Field(ge=6, le=10)] = 8
    count: Annotated[int, Field(ge=1, le=15)] = 10
    skills: Annotated[list[Skill], Field(min_length=1, max_length=len(Skill))] = Field(
        default_factory=lambda: list(Skill))
    notes: Annotated[str, Field(max_length=300)] = ""  # wishes about setting and style
    prompt: Annotated[str, Field(max_length=600)] = ""  # the person's own words, for the log


class PaperStatus(StrEnum):
    WRITING = "writing"
    CHECKING = "checking"
    VERIFYING = "verifying"  # every check passed; an outsider is solving it again
    RELEASED = "released"
    RECALLED = "recalled"
    FAILED = "failed"


class QuestionStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    HELD = "held"
    REPLACED = "replaced"


class JobKind(StrEnum):
    SMALL = "small"
    FULL = "full"
    AUDITION = "audition"


class JobStatus(StrEnum):
    OFFERED = "offered"
    WORKING = "working"
    PASSED = "passed"
    FAILED = "failed"
    ABANDONED = "abandoned"
    CANCELLED = "cancelled"


class Action(StrEnum):
    """Everything the activity log can record."""

    JOINED = "joined"
    JOIN_REFUSED = "join_refused"
    MESSAGE_ACCEPTED = "message_accepted"
    MESSAGE_BLOCKED = "message_blocked"
    PAPER_REQUESTED = "paper_requested"
    JOB_POSTED = "job_posted"
    APPLIED = "applied"
    PASSED_OVER = "passed_over"
    SHORTLISTED = "shortlisted"
    HIRED = "hired"
    JOB_ACCEPTED = "job_accepted"
    JOB_DECLINED = "job_declined"
    RESULT_RECEIVED = "result_received"
    QUESTION_APPROVED = "question_approved"
    QUESTION_REJECTED = "question_rejected"
    PAPER_RELEASED = "paper_released"
    PAPER_FAILED = "paper_failed"
    # These change a score
    JOB_PASSED = "job_passed"
    JOB_ABANDONED = "job_abandoned"
    WORK_WRONG = "work_wrong"
    PLANTED_FAILED = "planted_failed"
    WORK_RECALLED = "work_recalled"
    # These do not
    PLANTED_PASSED = "planted_passed"
    AUDITION_STARTED = "audition_started"
    AUDITION_MARKED = "audition_marked"
    REVIEW_RECEIVED = "review_received"
    SPOT_CHECK = "spot_check"
    QUESTION_HELD = "question_held"
    QUESTION_REINSTATED = "question_reinstated"
    QUESTION_REPLACED = "question_replaced"
    PAPER_RECALLED = "paper_recalled"
    AGENT_STOPPED = "agent_stopped"
    AGENT_RESUMED = "agent_resumed"
    AGENT_SUSPENDED = "agent_suspended"
    NETWORK_STOPPED = "network_stopped"
    NETWORK_RESUMED = "network_resumed"
    OWNER_JOINED = "owner_joined"
    OWNER_SIGNED_IN = "owner_signed_in"
    LOGIN_REFUSED = "login_refused"
    LOGIN_CHANGED = "login_changed"
    KEY_REPLACED = "key_replaced"
    KEY_ROLLED = "key_rolled"  # by the agent itself, every few minutes
    DISCUSSION_OPENED = "discussion_opened"
    DISCUSSION_TURN = "discussion_turn"
    DISCUSSION_CLOSED = "discussion_closed"
    LOG_MISMATCH = "log_mismatch"
    ACCOUNTS_LINKED = "accounts_linked"  # two owners who look like one person
    AGENT_STEP = "agent_step"
    QUERY_SENT = "query_sent"
    QUERY_ANSWERED = "query_answered"


class Receipt(Strict):
    """The server's signed word that entry `seq` of the log had this link."""

    seq: Annotated[int, Field(ge=1)]
    hash: Annotated[str, Field(max_length=64)]
    time: int
    signature: Annotated[str, Field(max_length=128)] = ""


class Event(Strict):
    seq: int = 0
    time: int
    action: Action
    agent_id: str = ""
    paper_id: str = ""
    job_id: str = ""
    question_id: str = ""
    reason: str = ""
    data: dict[str, Any] = Field(default_factory=dict)
    origin: Literal["live", "seed"] = "live"


class NetworkError(Exception):
    """A refusal the caller should see. `code` is stable, `message` is for people."""

    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status
