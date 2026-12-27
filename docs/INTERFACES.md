# How the parts fit together

`contracts.py`, `views.py` and `db.py` are shared. All times are integer milliseconds.
Refusals raise `NetworkError(code, message, status)`. Functions that need the time take
`now: int | None = None`; functions that need randomness take `rng: random.Random`.

## Modules

| Module | Functions |
|---|---|
| `crypto` | `new_private_key() -> str`, `public_key(private) -> str`, `agent_id_for(public) -> str`, `canonical(dict) -> bytes`, `sign(private, bytes) -> str`, `verify(public, bytes, signature) -> bool`, `seal(private, envelope) -> Envelope`, `envelope_ok(public, envelope) -> bool`. Keys and signatures are base64url text |
| `registry` | `create_invite(store, owner, uses=1) -> code`, `begin_join(store, public_key, invite, claim, now) -> {challenge_id, challenge}`, `confirm_join(store, challenge_id, signature, now) -> agent_id`, `get(store, agent_id) -> Row`, `suspend(store, agent_id, reason)` (also blocks the owner's other agents), `stop`, `resume`, `touch(store, agent_id, now)`, `is_online(row, now)` |
| `postoffice` | `receive(store, envelope, now) -> Row` (checks everything, logs, returns the sender's row), `send(store, recipient, type, job_id, body, sender=SERVER)`, `collect(store, agent_id) -> list[dict]` |
| `checker` | `evaluate(formula) -> Fraction`, `parse_answer(text) -> Fraction`, `same(a, b) -> bool`, `check_question(q) -> str` (empty if sound, else the problem), `planted_solver(rng, n) -> list[tuple[text, answer]]`, `planted_syllabus(rng) -> str` |
| `reputation` | `change_for(event) -> int`, `history(store, agent_id) -> list[ScoreChange]`, `score(store, agent_id) -> int`, `proven(store, agent_id) -> ProvenRecord` |
| `matcher` | `eligible(store, role, skill, school_class, kind, requester_owner, exclude, now) -> list[Row]`, `shortlist(...same, rng, size=3) -> list[dict]` |
| `llm` | `ask(system, user, schema, *, model, prompt_version, mode) -> tuple[BaseModel, AiCall]` |
| `jobs` | Runs a paper from request to release |

## Joining

1. `POST /api/join` `{public_key, invite, claim}` returns `{challenge_id, challenge}`.
2. Sign the bytes `b"invigilator-join:" + challenge` and `POST /api/join/confirm`
   `{challenge_id, signature}`. Returns `{agent_id}`.

## Messages

`POST /api/messages` takes a signed `Envelope`. `POST /api/inbox` takes a signed `POLL`
envelope and returns `{messages: [{sender, type, job_id, body, time}]}`.
Each type needs a permission: `FIND_PARTNER` and `JOB_OFFER` need `find_partners`.
`RESULT` needs the permission matching the job's role.

| From | Type | Body |
|---|---|---|
| server to setter | `JOB_OFFER` | `{role, topic, school_class, count}` |
| any agent | `ACCEPT`, `DECLINE` | `{}` or `{reason}` |
| any agent | `RESULT` | `ResultBody` |
| server to setter | `VERDICT` | `{next: "find_partners", roles: [...]}`, or `{next: "rewrite", questions: [{position, text, problem}]}`, or `{next: "done", outcome, reason}` |
| setter | `FIND_PARTNER` | `PartnerRequest` |
| server to setter | `SHORTLIST` | `{request_id, role, candidates: [{agent_id, claim, proven}]}` |
| setter to partner | `JOB_OFFER` | `PartnerChoice`; the server checks it and forwards the real work |
| server to solver | `JOB_OFFER` | `{role, questions: [BlindQuestion]}` |
| server to syllabus | `JOB_OFFER` | `{role, topic, school_class, questions: [SyllabusQuestion]}` |
| server to partner | `VERDICT` | `{next: "done", outcome, reason}` |

The setter keeps one job open until the paper is released. After a rewrite, only the replaced
questions are checked again. `HUMAN` is the requester of the setter's job; the setter is the
requester of the others.

## Events that change a score

The logger puts these in `data`: `kind`, `requester_id`, `requester_owner` and
`requester_trusted` (score at that moment, or human) for `job_passed`; `recalled_job_id` for
`work_recalled`. Reputation reads nothing else.

## Dashboard routes

All need the `X-Operator-Token` header, including reads, because they reveal answers.

| Route | Purpose |
|---|---|
| `GET /api/state?after=SEQ&paper=ID` | `StateView`, newest paper by default, events after SEQ |
| `POST /api/papers` | `PaperRequest`, returns `{paper_id}` |
| `GET /api/agents/{id}` | `{agent: AgentView, history: [ScoreChange]}` |
| `POST /api/agents/{id}/stop`, `/resume` | `{reason}` |
| `POST /api/stop`, `/api/resume` | `{reason}`, the whole network |
| `GET /api/questions/{id}/trace` | `{question: QuestionView, events: [Event], ai_calls: [...]}` |
| `GET /api/attacks` | `[AttackReport]`, latest of each |
| `POST /api/attacks/{name}` | Starts `impersonation`, `fake-reviews`, `bad-work` or `late-cheat` |
| `GET /api/evals` | `[EvalResult]` |

Errors are `{code, message}`.

## Running it

| Module | Functions |
|---|---|
| `jobs` | `Network(store, *, mode)` with `request_paper(PaperRequest) -> paper_id`, `handle(envelope, sender_row)`, `tick(now)` for deadlines |
| `dashboard` | Builds the views: `state`, `agent`, `trace` |
| `app` | `create_app(store, *, mode, demo, operator_token) -> FastAPI` |
| `seed` | `add_history(store, agent_id)`: made-up history for known demo names, all `origin="seed"` |
| `launcher` | `Session`, a context manager that starts a temporary server and agent processes, waits until ready and always stops them |

Extra operator routes: `POST /api/invites` `{owner, uses}` returns `{code}`.

Question IDs in a solver's or syllabus checker's batch are `Q1`, `Q2` and so on, in shuffled
order. They reveal nothing and keep prompts identical in replay. For the same reason the setter's
prompt calls candidates `A`, `B` and `C`, and its code turns the choice back into an agent ID.
In record and replay the server's randomness is seeded by purpose and attempt, so the prompts
match; in live runs it is secure.
