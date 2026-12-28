"""Every message passes through here: checked, logged, then delivered to an inbox."""
import json
import sqlite3

from invigilator import crypto, registry
from invigilator.contracts import (
    ROLE_PERMISSIONS,
    SERVER,
    Action,
    AgentStatus,
    Envelope,
    MessageType,
    NetworkError,
    Permission,
    Role,
)
from invigilator.db import Store, now_ms

WINDOW_MS = 60_000
MAX_BODY_BYTES = 32_000
MAX_A_MINUTE = 900  # from one agent. The busiest honest one asks for its messages 300 times
QUIET_MS = 6_000  # how long an idle agent must be silent before another program may take over
UNPROVEN = {"bad_signature", "unknown_sender"}  # nobody can say who sent these

ANY_AGENT = {MessageType.POLL, MessageType.ACCEPT, MessageType.DECLINE, MessageType.REVIEW,
             MessageType.DISCUSS, MessageType.APPLY, MessageType.QUERY, MessageType.ANSWER,
             MessageType.STEP}
NEEDS_FIND_PARTNERS = {MessageType.FIND_PARTNER, MessageType.JOB_OFFER}
RESULT_PERMISSION = {
    Role.SETTER: Permission.WRITE_QUESTIONS,
    Role.SOLVER: Permission.SUBMIT_ANSWERS,
    Role.SYLLABUS: Permission.SUBMIT_SYLLABUS_REVIEW,
}


def receive(store: Store, envelope: Envelope, now: int | None = None,
            quiet: bool = False) -> sqlite3.Row:
    """Return the sender's row, or log the refusal and raise.

    `quiet` refuses false messages without looking into them, so a flood of them costs little and
    cannot bury the log.

    Call this outside `store.tx()`, or a rollback would erase the record of a blocked message.
    """
    now = now_ms() if now is None else now
    try:
        sender = _authenticate(store, envelope)
    except NetworkError as error:
        if quiet and error.code in UNPROVEN:
            raise
        if error.code == "bad_signature":
            error = _old_key(store, envelope, now) or error
        # The named sender did not write this, so it must not appear on their record
        store.log(Action.MESSAGE_BLOCKED, time=now, reason=error.message, data={
            "code": error.code, "type": envelope.type, "claimed_sender": envelope.sender})
        if error.code == "bad_signature":
            _suspend_forger(store, envelope)
        raise error from None

    job = store.one("SELECT * FROM jobs WHERE job_id = ?", envelope.job_id)
    known = {"agent_id": envelope.sender, "job_id": envelope.job_id,
             "paper_id": job["paper_id"] if job else ""}
    is_poll = envelope.type == MessageType.POLL
    try:
        _check_fresh(store, envelope, now)
        _check_one_program(store, envelope, sender, now)
        registry.touch(store, envelope.sender, now)
        _check_not_stopped(store, sender)
        _check_allowed(envelope, sender, job)
        if registry.hidden_text(envelope.body):
            raise NetworkError("hidden_text", "The message contains invisible characters, which"
                               " can carry orders that people do not see.")
    except NetworkError as error:
        # Agents keep polling while stopped, and logging that every second would bury the log
        if error.code != "too_fast" and not (is_poll and error.code in {
                "agent_blocked", "network_stopped", "wait_for_other"}):
            store.log(Action.MESSAGE_BLOCKED, time=now, reason=error.message,
                      data={"code": error.code, "type": envelope.type}, **known)
        raise
    if not is_poll and envelope.type != MessageType.STEP:  # a step gets its own entry
        store.log(Action.MESSAGE_ACCEPTED, time=now,
                  data={"type": envelope.type, "recipient": envelope.recipient}, **known)
    return sender


def _authenticate(store: Store, envelope: Envelope) -> sqlite3.Row:
    try:
        size = len(crypto.canonical(envelope.body))
    except (ValueError, RecursionError):
        raise NetworkError("bad_body", "The message body is not plain JSON.") from None
    if size > MAX_BODY_BYTES:
        raise NetworkError("too_large", "The message body is too large.", 413)
    sender = store.one("SELECT * FROM agents WHERE agent_id = ?", envelope.sender)
    if sender is None:
        raise NetworkError("unknown_sender", "The sender has not joined.", 401)
    if not crypto.envelope_ok(sender["public_key"], envelope):
        raise NetworkError("bad_signature", "The signature is not the sender's.", 401)
    return sender


def _old_key(store: Store, envelope: Envelope, now: int) -> NetworkError | None:
    """What to say if this was signed with a key that the agent has since replaced."""
    me = envelope.sender
    trail = store.all("SELECT public_key FROM key_trail WHERE agent_id = ?"
                      " ORDER BY rowid DESC LIMIT 50", me)
    if not any(crypto.envelope_ok(row["public_key"], envelope) for row in trail):
        return None
    runs = [row["run"] for row in
            store.all("SELECT run FROM runs WHERE agent_id = ? ORDER BY rowid", me)]
    if envelope.run in runs[:-1]:
        # The agent itself is back, and another program swapped the key while it was away
        try:
            _check_fresh(store, envelope, now)  # or a recorded message could stop an agent
        except NetworkError as stale:
            return stale
        stolen = "Another program replaced this agent's key, so it may be stolen"
        registry.stop(store, me, stolen, by=registry.STOLEN)
        return NetworkError("key_in_two_places", stolen + ".", 403)
    return NetworkError("old_key", "This key was replaced, so a copy of it is worthless.", 401)


def _suspend_forger(store: Store, envelope: Envelope) -> None:
    """If another agent's key made this signature, that agent forged the sender's name.

    This cannot frame anyone. The signature covers the sender field, so a genuine message with
    its sender swapped fits no key. Only the forger's own key can sign someone else's name.
    """
    # shortcut: tries every key for each bad signature, add a rate limit for large networks
    for agent in store.all("SELECT * FROM agents WHERE agent_id != ? AND status != ?",
                           envelope.sender, AgentStatus.SUSPENDED):
        if crypto.envelope_ok(agent["public_key"], envelope):
            victim = registry.get(store, envelope.sender)["name"]
            registry.suspend(store, agent["agent_id"],
                             f"Signed a message with its own key while claiming to be {victim}")
            return


def _check_fresh(store: Store, envelope: Envelope, now: int) -> None:
    if abs(now - envelope.time) > WINDOW_MS:
        raise NetworkError("expired", "The message time is more than 60 seconds away.", 401)
    # Safe to forget: a message this old is refused by the check above
    store.run("DELETE FROM nonces WHERE time < ?", now - WINDOW_MS)
    if store.one("SELECT COUNT(*) AS n FROM nonces WHERE sender = ?",
                 envelope.sender)["n"] >= MAX_A_MINUTE:
        raise NetworkError("too_fast", "This agent sends too many messages. Slow down.", 429)
    if not store.run("INSERT OR IGNORE INTO nonces VALUES (?, ?, ?)",
                     envelope.sender, envelope.nonce, envelope.time):
        raise NetworkError("repeated", "This message was already used.", 409)


def _check_one_program(store: Store, envelope: Envelope, sender: sqlite3.Row, now: int) -> None:
    """Keep a copy of an agent's key out while the agent itself is here.

    A second program must wait until the first has gone quiet. A restarted agent only waits a
    moment. If the first program speaks up meanwhile, both are alive, so one of them is a thief.
    """
    me, run = envelope.sender, envelope.run
    newest = store.one("SELECT run FROM runs WHERE agent_id = ? ORDER BY rowid DESC LIMIT 1", me)
    stolen = "Two programs are using this agent's key, so it may be stolen"
    if newest is None or newest["run"] == run:
        store.run("INSERT OR IGNORE INTO runs VALUES (?, ?)", me, run)
        if store.one("SELECT 1 FROM rival_runs WHERE agent_id = ?", me) is None:
            return
    elif store.one("SELECT 1 FROM runs WHERE agent_id = ? AND run = ?", me, run) is None:
        # An agent at work can be silent until its deadline
        busy = store.one("SELECT MAX(deadline) AS until FROM jobs WHERE agent_id = ? AND status"
                         " = 'working'", me)["until"] or 0
        if now < max(sender["last_seen"] + QUIET_MS, busy):
            store.run("INSERT OR IGNORE INTO rival_runs VALUES (?, ?)", me, run)
            raise NetworkError("wait_for_other", "Another program was using this key a moment ago."
                               " Wait until it has been quiet for a while.", 409)
        store.run("DELETE FROM rival_runs WHERE agent_id = ?", me)
        store.run("INSERT INTO runs VALUES (?, ?)", me, run)
        return
    registry.stop(store, me, stolen, by=registry.STOLEN)
    raise NetworkError("key_in_two_places", stolen + ".", 403)


def _check_not_stopped(store: Store, sender: sqlite3.Row) -> None:
    if sender["status"] != AgentStatus.ACTIVE:
        raise NetworkError("agent_blocked", f"This agent is {sender['status']}.", 403)
    if store.setting("paused") == "1":
        raise NetworkError("network_stopped", "A person has stopped the network.", 423)


def _check_allowed(envelope: Envelope, sender: sqlite3.Row, job: sqlite3.Row | None) -> None:
    kind = envelope.type
    recipient = envelope.body.get("agent_id") if kind == MessageType.JOB_OFFER else SERVER
    if envelope.recipient != recipient:
        raise NetworkError("wrong_recipient", "This message is addressed to the wrong place.")
    if kind in ANY_AGENT:
        return
    if kind in NEEDS_FIND_PARTNERS:
        needed = Permission.FIND_PARTNERS
    elif kind == MessageType.RESULT:
        if job is None or job["agent_id"] != sender["agent_id"]:
            raise NetworkError("not_your_job", "This job belongs to another agent.", 403)
        needed = RESULT_PERMISSION[Role(job["role"])]
    else:
        raise NetworkError("server_only", "Only the server sends this kind of message.", 403)
    if needed not in ROLE_PERMISSIONS[Role(sender["role"])]:
        raise NetworkError("no_permission", f"This agent lacks the {needed} permission.", 403)


def send(store: Store, recipient: str, type: MessageType, job_id: str, body: dict,
         sender: str = SERVER) -> None:
    store.run("INSERT INTO messages (recipient, sender, type, job_id, body, time)"
              " VALUES (?, ?, ?, ?, ?, ?)",
              recipient, sender, type, job_id, json.dumps(body), now_ms())


def collect(store: Store, agent_id: str) -> list[dict]:
    """Hand over waiting messages, each one once."""
    # shortcut: a reply lost on the way is not resent, add acknowledgements for real networks
    with store.tx():
        rows = store.all("SELECT * FROM messages WHERE recipient = ? AND delivered = 0"
                         " ORDER BY id", agent_id)
        store.run("UPDATE messages SET delivered = 1 WHERE recipient = ? AND delivered = 0",
                  agent_id)
    return [{"sender": r["sender"], "type": r["type"], "job_id": r["job_id"],
             "body": json.loads(r["body"]), "time": r["time"]} for r in rows]
