"""Who is on the network: invites, joining, and being stopped or suspended."""
import json
import secrets
import sqlite3
import unicodedata

from invigilator import crypto
from invigilator.contracts import HUMAN, SERVER, Action, AgentStatus, CardClaim, NetworkError
from invigilator.db import Store, now_ms

JOIN_PREFIX = b"invigilator-join:"
CHALLENGE_MS = 60_000
OFFLINE_MS = 15_000
WAITING_MS = 15 * 60_000
STOLEN = "stolen-key"  # who stopped an agent, when the network did it for this reason
MAX_WAITING = 200  # agents waiting for their owner
CODE_LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # none that look alike


def name_key(name: str) -> str:
    """Names that look alike share a key, so MathSo1ver cannot sit beside MathSolver."""
    # Printable ASCII only: this shuts out lookalike letters from every other alphabet at once
    if not (name.isascii() and name.isprintable()):
        return ""
    key = name.lower().replace("rn", "m").replace("vv", "w")
    return "".join(c for c in key.translate(str.maketrans("il|!o", "11110")) if c.isalnum())


RESERVED = {name_key(SERVER), name_key(HUMAN)}


def create_invite(store: Store, owner: str, uses: int = 1) -> str:
    code = secrets.token_urlsafe(12)
    store.run("INSERT INTO invites VALUES (?, ?, ?)", code, owner, uses)
    return code


def _owner_of(store: Store, invite: str) -> str:
    row = store.one("SELECT owner FROM invites WHERE code = ? AND uses_left > 0", invite)
    if row is None:
        raise NetworkError("bad_invite", "This invite code is not valid.", 403)
    return row["owner"]


def hidden_text(value: object) -> bool:
    """Whether any text holds characters that people cannot see but an AI can read."""
    # shortcut: some Indian scripts and emoji need invisible joiners. Allow those between letters
    # of such a script before taking papers in other languages
    if isinstance(value, str):
        return any(unicodedata.category(c) in {"Cf", "Cc", "Co", "Cs", "Cn"} and c not in "\n\t"
                   for c in value)
    if isinstance(value, dict):
        return any(hidden_text(part) for pair in value.items() for part in pair)
    return isinstance(value, list) and any(hidden_text(part) for part in value)


def _check_card(claim: CardClaim) -> None:
    if hidden_text(claim.model_dump(mode="json")):
        raise NetworkError("hidden_text", "The card contains invisible characters.")


def _check_join(store: Store, public_key: str, owner: str, claim: CardClaim) -> str:
    """Return the agent_id, or raise with the reason this agent may not join.

    The owner is empty while an agent waits for one to approve it.
    """
    if store.one("SELECT 1 FROM agents WHERE owner = ? AND status = ?",
                 owner, AgentStatus.SUSPENDED):
        raise NetworkError("owner_suspended", "This owner has a suspended agent.", 403)
    agent_id = _check_new_key(store, public_key)
    key = name_key(claim.name)
    if not key or key in RESERVED:
        raise NetworkError(
            "name_not_allowed", "Use plain English letters and digits, and not a reserved name.")
    if store.one("SELECT 1 FROM agents WHERE name_key = ?", key):
        raise NetworkError("name_taken", "This name is the same as, or looks like, an existing"
                           " agent's name.", 409)
    return agent_id


def _log_refusal(store: Store, error: NetworkError, name: str, now: int) -> None:
    store.log(Action.JOIN_REFUSED, time=now, reason=error.message,
              data={"code": error.code, "name": name})


def begin_join(store: Store, public_key: str, invite: str, claim: CardClaim,
               now: int | None = None) -> dict[str, str]:
    """Without an invite, the agent will wait for a signed-in owner to approve it."""
    now = now_ms() if now is None else now
    try:
        if replacing(store, invite, now):
            _check_new_key(store, public_key)
        else:
            _check_join(store, public_key, _owner_of(store, invite) if invite else "", claim)
        _check_card(claim)
    except NetworkError as error:
        _log_refusal(store, error, claim.name, now)
        raise
    # Without an invite anyone can ask, so there is a limit
    if not invite and store.one("SELECT COUNT(*) AS n FROM challenges WHERE invite = '' AND"
                                " expires >= ?", now)["n"] >= MAX_WAITING:
        raise NetworkError("too_many_waiting", "Too many agents are joining. Try later.", 429)
    challenge_id, challenge = secrets.token_urlsafe(16), secrets.token_urlsafe(32)
    store.run("DELETE FROM challenges WHERE expires < ?", now)
    store.run("INSERT INTO challenges VALUES (?, ?, ?, ?, ?, ?)", challenge_id, challenge,
              public_key, invite, claim.model_dump_json(), now + CHALLENGE_MS)
    return {"challenge_id": challenge_id, "challenge": challenge}


def confirm_join(store: Store, challenge_id: str, signature: str, now: int | None = None) -> str:
    """Return the new agent's ID, or a code for its owner to approve if it had no invite."""
    now = now_ms() if now is None else now
    with store.tx():
        row = store.one("SELECT * FROM challenges WHERE challenge_id = ?", challenge_id)
        store.run("DELETE FROM challenges WHERE challenge_id = ?", challenge_id)
    name = CardClaim.model_validate_json(row["claim"]).name if row else ""
    try:
        if row is None or row["expires"] < now:
            raise NetworkError("bad_challenge", "This challenge is unknown, used or expired.", 403)
        if not crypto.verify(row["public_key"], JOIN_PREFIX + row["challenge"].encode(), signature):
            raise NetworkError("bad_signature", "The signature does not match the key.", 403)
        with store.tx():
            if not row["invite"]:
                return _wait_for_owner(store, row, now)
            if agent := replacing(store, row["invite"], now):
                return _replace_key(store, agent, row["public_key"], now)
            # Checked again: someone else may have joined since the challenge was issued
            owner = _owner_of(store, row["invite"])
            store.run("UPDATE invites SET uses_left = uses_left - 1 WHERE code = ?", row["invite"])
            return add_agent(store, row["public_key"], row["claim"], owner, f"Invited by {owner}",
                             now)
    except NetworkError as error:  # logged here, after any rollback
        _log_refusal(store, error, name, now)
        raise


def _wait_for_owner(store: Store, row: sqlite3.Row, now: int) -> str:
    store.run("DELETE FROM waiting WHERE expires < ? OR public_key = ?", now, row["public_key"])
    if store.one("SELECT COUNT(*) AS n FROM waiting")["n"] >= MAX_WAITING:
        raise NetworkError("too_many_waiting", "Too many agents are waiting. Try later.", 429)
    letters = "".join(secrets.choice(CODE_LETTERS) for _ in range(8))
    code = f"{letters[:4]}-{letters[4:]}"
    store.run("INSERT INTO waiting VALUES (?, ?, ?, ?)", code, row["public_key"], row["claim"],
              now + WAITING_MS)
    return code


def add_agent(store: Store, public_key: str, card: str, owner: str, reason: str,
              now: int | None = None) -> str:
    now = now_ms() if now is None else now
    claim = CardClaim.model_validate_json(card)
    agent_id = _check_join(store, public_key, owner, claim)
    store.run("INSERT INTO agents VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", agent_id,
              public_key, claim.name, name_key(claim.name), owner, claim.role,
              card, AgentStatus.ACTIVE, now, now)
    store.log(Action.JOINED, time=now, agent_id=agent_id, reason=reason,
              data={"name": claim.name, "owner": owner})
    return agent_id


# ---- a new key for an agent whose old one was copied ----


def create_key_code(store: Store, agent_id: str) -> str:
    """A one-time code. A program that joins with it takes over this agent and its record."""
    code = secrets.token_urlsafe(16)
    store.run("INSERT OR REPLACE INTO key_codes VALUES (?, ?, ?)", code, agent_id,
              now_ms() + WAITING_MS)
    return code


def replacing(store: Store, code: str, now: int) -> sqlite3.Row | None:
    """The agent this code gives a new key to, if it is such a code."""
    return store.one("SELECT agents.* FROM key_codes JOIN agents USING (agent_id)"
                     " WHERE code = ? AND expires >= ? AND status != ?", code, now,
                     AgentStatus.SUSPENDED)


def _check_new_key(store: Store, public_key: str) -> str:
    """Return the ID this key would give a new agent, or raise if it was ever used here."""
    try:
        agent_id = crypto.agent_id_for(public_key)
    except ValueError:
        raise NetworkError("bad_key", "The public key is not valid.") from None
    # An agent's ID comes from its first key, so this also shuts out keys that were replaced
    if store.one("SELECT 1 FROM agents WHERE agent_id = ? OR public_key = ?", agent_id,
                 public_key) or store.one("SELECT 1 FROM old_keys WHERE public_key = ?",
                                          public_key):
        raise NetworkError("key_in_use", "This key already belongs to an agent.", 409)
    return agent_id


def _replace_key(store: Store, agent: sqlite3.Row, public_key: str, now: int) -> str:
    """The ID, card, owner and record stay. The old key is worth nothing from now on."""
    _check_new_key(store, public_key)
    agent_id = agent["agent_id"]
    store.run("DELETE FROM key_codes WHERE agent_id = ?", agent_id)
    _forget_runs(store, agent_id)
    _set_key(store, agent, public_key, now)
    store.log(Action.KEY_REPLACED, time=now, agent_id=agent_id,
              reason=f"Asked for by {agent['owner']}, signed in. The old key stopped working")
    stopped = store.one("SELECT data FROM events WHERE agent_id = ? AND action = ?"
                        " ORDER BY seq DESC LIMIT 1", agent_id, Action.AGENT_STOPPED)
    if (agent["status"] == AgentStatus.STOPPED
            and json.loads(stopped["data"]).get("by") == STOLEN):
        _set_status(store, agent_id, AgentStatus.ACTIVE, Action.AGENT_RESUMED,
                    "It has a new key, so the thief is shut out")
    return agent_id


def _set_key(store: Store, agent: sqlite3.Row, public_key: str, now: int) -> None:
    store.run("INSERT OR IGNORE INTO old_keys VALUES (?)", agent["public_key"])
    store.run("INSERT OR IGNORE INTO key_trail VALUES (?, ?)", agent["public_key"],
              agent["agent_id"])
    store.run("UPDATE agents SET public_key = ?, last_seen = ? WHERE agent_id = ?", public_key,
              now, agent["agent_id"])


def roll_key(store: Store, agent_id: str, public_key: str, proof: str) -> None:
    """An agent swaps its key for a fresh one, so a copy of the old one stops working."""
    with store.tx():
        _check_new_key(store, public_key)
        if not crypto.next_key_ok(public_key, agent_id, proof):
            raise NetworkError("bad_key", "There is no proof that the sender holds the new key.")
        now = now_ms()
        _set_key(store, get(store, agent_id), public_key, now)
        store.log(Action.KEY_ROLLED, time=now, agent_id=agent_id,
                  reason="Keys are short-lived. A copy of the old one is worth nothing now")


def _forget_runs(store: Store, agent_id: str) -> None:
    store.run("DELETE FROM runs WHERE agent_id = ?", agent_id)
    store.run("DELETE FROM rival_runs WHERE agent_id = ?", agent_id)


def circle(store: Store, owner: str) -> set[str]:
    """This owner, and every other that looks like the same person: see `accounts.sign_up`."""
    found, waiting = {owner}, [owner]
    links = [e.data["owners"] for e in store.events(actions=(Action.ACCOUNTS_LINKED,))]
    while waiting:
        name = waiting.pop()
        for pair in links:
            if name in pair and (new := set(pair) - found):
                found |= new
                waiting += new
    return found


def get(store: Store, agent_id: str) -> sqlite3.Row:
    row = store.one("SELECT * FROM agents WHERE agent_id = ?", agent_id)
    if row is None:
        raise NetworkError("unknown_agent", "There is no agent with this ID.", 404)
    return row


def _set_status(store: Store, agent_id: str, status: AgentStatus, action: Action,
                reason: str, by: str = "") -> None:
    store.run("UPDATE agents SET status = ? WHERE agent_id = ?", status, agent_id)
    store.log(action, agent_id=agent_id, reason=reason, data={"by": by} if by else {})


def suspend(store: Store, agent_id: str, reason: str) -> None:
    """Block a cheat and every other agent with the same owner."""
    with store.tx():
        cheat = get(store, agent_id)
        for row in store.all("SELECT * FROM agents WHERE owner = ? AND status != ?",
                             cheat["owner"], AgentStatus.SUSPENDED):
            why = reason if row["agent_id"] == agent_id else (
                f"Same owner as {cheat['name']}, which was suspended: {reason}")
            _set_status(store, row["agent_id"], AgentStatus.SUSPENDED,
                        Action.AGENT_SUSPENDED, why)


def stop(store: Store, agent_id: str, reason: str, by: str = "") -> None:
    """`by` is the owner, if it was them. They can undo only their own pause."""
    with store.tx():
        if get(store, agent_id)["status"] == AgentStatus.ACTIVE:
            _set_status(store, agent_id, AgentStatus.STOPPED, Action.AGENT_STOPPED, reason, by)


def resume(store: Store, agent_id: str, reason: str) -> None:
    with store.tx():
        status = get(store, agent_id)["status"]
        if status == AgentStatus.SUSPENDED:
            raise NetworkError("suspended", "A suspended agent cannot be resumed.", 409)
        if status == AgentStatus.STOPPED:
            _forget_runs(store, agent_id)  # start watching afresh
            _set_status(store, agent_id, AgentStatus.ACTIVE, Action.AGENT_RESUMED, reason)


def touch(store: Store, agent_id: str, now: int) -> None:
    store.run("UPDATE agents SET last_seen = ? WHERE agent_id = ?", now, agent_id)


def is_online(row: sqlite3.Row, now: int) -> bool:
    return now - row["last_seen"] <= OFFLINE_MS
