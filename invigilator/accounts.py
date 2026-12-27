"""Owners: signing in, and approving the keys of their own agents.

A login makes an owner accountable. It does not prove that two accounts are two people.
"""
import hashlib
import json
import secrets
import sqlite3
import time

from invigilator import registry
from invigilator.contracts import Action, AgentStatus, NetworkError
from invigilator.db import Store, now_ms

SESSION_MS = 12 * 3_600_000
MAX_AGENTS = 5  # for each owner
MAX_TRIES, LOCK_SECONDS = 5, 60


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Limit:
    """At most `most` tries from one address in `seconds`. Slows down mass sign-ups."""

    # shortcut: forgotten on restart, and one person can have many addresses. Checking who people
    # really are would take an outside identity service
    def __init__(self, most: int, seconds: int, what: str):
        self.most, self.seconds, self.what = most, seconds, what
        self._seen: dict[str, list[float]] = {}

    def check(self, address: str) -> None:
        now = time.monotonic()
        recent = [t for t in self._seen.get(address, []) if now - t < self.seconds]
        if len(recent) >= self.most:
            raise NetworkError("too_fast", f"Too many {self.what} from this address. Try again in a"
                               " few minutes.", 429)
        if len(self._seen) > 10_000:
            self._seen.clear()
        self._seen[address] = [*recent, now]


class Accounts:
    def __init__(self, store: Store):
        self.store = store
        # shortcut: forgotten on restart, and only per name. Limit by address before going public
        self._failed: dict[str, list[float]] = {}

    def sign_up(self, name: str, password: str) -> str:
        name = name.strip()
        key = registry.name_key(name)
        if len(key) < 3 or key in registry.RESERVED:
            raise NetworkError("name_not_allowed", "Use at least 3 plain English letters or"
                               " digits, and not a reserved name.")
        salt = secrets.token_bytes(16)
        hashed = _hash(password, salt)
        with self.store.tx():
            # Also not an owner who was invited, or a stranger could claim to be them
            owners = self.store.all("SELECT owner AS name FROM agents UNION SELECT owner FROM"
                                    " invites UNION SELECT name FROM users")
            if any(registry.name_key(row["name"]) == key for row in owners):
                raise NetworkError("name_taken", "This name is the same as, or looks like, an"
                                   " existing owner's name.", 409)
            self.store.run("INSERT INTO users VALUES (?, ?, ?, ?)", name, salt.hex(),
                           hashed.hex(), now_ms())
            self.store.log(Action.OWNER_JOINED, data={"owner": name})
        return self._open_session(name)

    def sign_in(self, name: str, password: str) -> str:
        name = name.strip()
        recent = [t for t in self._failed.get(name, []) if time.monotonic() - t < LOCK_SECONDS]
        if len(recent) >= MAX_TRIES:
            raise NetworkError("too_many_tries", "Too many wrong tries. Wait a minute.", 429)
        user = self.store.one("SELECT * FROM users WHERE name = ?", name)
        # Hashed even for an unknown name, so the time taken does not say which names exist
        given = _hash(password, bytes.fromhex(user["salt"]) if user else b"0" * 16)
        if user is None or not secrets.compare_digest(given.hex(), user["password"]):
            if len(self._failed) > 10_000:
                self._failed.clear()
            self._failed[name] = [*recent, time.monotonic()]
            raise NetworkError("wrong_login", "The name or password is wrong.", 401)
        self._failed.pop(name, None)
        return self._open_session(user["name"])

    def _open_session(self, name: str) -> str:
        token = secrets.token_urlsafe(32)
        self.store.run("DELETE FROM sessions WHERE expires < ?", now_ms())
        self.store.run("INSERT INTO sessions VALUES (?, ?, ?)", _token_hash(token), name,
                       now_ms() + SESSION_MS)
        return token

    def owner(self, token: str) -> str:
        row = self.store.one("SELECT name FROM sessions WHERE token = ? AND expires >= ?",
                             _token_hash(token), now_ms())
        if row is None:
            raise NetworkError("not_signed_in", "Sign in first.", 401)
        return row["name"]

    def sign_out(self, token: str) -> None:
        self.store.run("DELETE FROM sessions WHERE token = ?", _token_hash(token))

    # ---- agents waiting for their owner ----

    def waiting(self, code: str) -> sqlite3.Row:
        row = self.store.one("SELECT * FROM waiting WHERE code = ? AND expires >= ?",
                             code.strip().upper(), now_ms())
        if row is None:
            raise NetworkError("unknown_code", "This code is unknown, used or expired. Start the"
                               " agent again for a new one.", 404)
        return row

    def approve(self, owner: str, code: str) -> str:
        with self.store.tx():
            row = self.waiting(code)
            mine = self.store.one("SELECT COUNT(*) AS n FROM agents WHERE owner = ?", owner)["n"]
            if mine >= MAX_AGENTS:
                raise NetworkError("too_many_agents", f"An owner can have {MAX_AGENTS} agents.",
                                   409)
            agent_id = registry.add_agent(self.store, row["public_key"], row["claim"], owner,
                                          f"Approved by {owner}, who was signed in")
            self.store.run("DELETE FROM waiting WHERE code = ?", row["code"])
        return agent_id

    # ---- what an owner may do to their own agents ----

    def mine(self, owner: str, agent_id: str) -> sqlite3.Row:
        row = self.store.one("SELECT * FROM agents WHERE agent_id = ? AND owner = ?",
                             agent_id, owner)
        if row is None:  # the same answer whether or not it exists
            raise NetworkError("not_yours", "You have no agent with this ID.", 404)
        return row

    def pause(self, owner: str, agent_id: str) -> None:
        self.mine(owner, agent_id)
        registry.stop(self.store, agent_id, f"Paused by its owner, {owner}", by=owner)

    def new_key(self, owner: str, agent_id: str) -> str:
        """A code for replacing a stolen key. Only the login can ask, never the key itself."""
        if self.mine(owner, agent_id)["status"] == AgentStatus.SUSPENDED:
            raise NetworkError("suspended", "A suspended agent cannot have a new key.", 409)
        return registry.create_key_code(self.store, agent_id)

    def resume(self, owner: str, agent_id: str) -> None:
        """Owners can undo only their own pause, not a stop by the operator or the network."""
        agent = self.mine(owner, agent_id)
        stopped = self.store.one("SELECT data FROM events WHERE agent_id = ? AND action = ?"
                                 " ORDER BY seq DESC LIMIT 1", agent_id, Action.AGENT_STOPPED)
        if (agent["status"] == AgentStatus.STOPPED
                and json.loads(stopped["data"]).get("by") != owner):
            raise NetworkError("not_your_stop", "Only the person who runs the network can resume"
                               " this agent.", 403)
        registry.resume(self.store, agent_id, f"Resumed by its owner, {owner}")

