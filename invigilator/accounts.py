"""Owners: signing in, and approving the keys of their own agents.

A login makes an owner accountable. It does not prove that two accounts are two people, so
accounts opened from one address within half an hour are treated as one owner.
"""
import hashlib
import json
import secrets
import sqlite3
import time

from invigilator import logins, registry
from invigilator.contracts import Action, AgentStatus, NetworkError
from invigilator.db import Store, now_ms

LOGIN_MS, IDLE_MS = 12 * 3_600_000, 3_600_000  # a login ends after this long, or this long unused
MAX_AGENTS = 5  # for each owner
LINK_MS = 30 * 60_000  # sign-ups from one address this close together look like one person
SEEN_BY_OWNER = (Action.OWNER_JOINED, Action.OWNER_SIGNED_IN, Action.LOGIN_REFUSED,
                 Action.LOGIN_CHANGED, Action.KEY_REPLACED)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Limit:
    """At most `most` tries from one address in `seconds`. Slows down mass sign-ups."""

    # shortcut: forgotten on restart, and one person can have many addresses. Checking who people
    # really are would take an outside identity service
    def __init__(self, most: int, seconds: int, what: str):
        self.most, self.seconds, self.what = most, seconds, what
        self._seen: dict[str, list[float]] = {}

    def _recent(self, address: str) -> list[float]:
        now = time.monotonic()
        return [t for t in self._seen.get(address, []) if now - t < self.seconds]

    def over(self, address: str) -> bool:
        return len(self._recent(address)) >= self.most

    def check(self, address: str) -> None:
        if self.over(address):
            raise NetworkError("too_fast", f"Too many {self.what} from this address. Try again in a"
                               " few minutes.", 429)
        self.add(address)

    def add(self, address: str) -> None:
        if len(self._seen) > 10_000:
            self._seen.clear()
        self._seen[address] = [*self._recent(address)[-self.most:], time.monotonic()]


class Accounts:
    def __init__(self, store: Store):
        self.store = store
        self.guesses, self.second = logins.Guesses(store), logins.SecondStep(store)

    def sign_up(self, name: str, password: str, address: str = "") -> str:
        name = name.strip()
        key = registry.name_key(name)
        if len(key) < 3 or key in registry.RESERVED:
            raise NetworkError("name_not_allowed", "Use at least 3 plain English letters or"
                               " digits, and not a reserved name.")
        logins.check_new_password(name, password)
        salt = secrets.token_bytes(16)
        hashed = logins.hash_password(password, salt)
        with self.store.tx():
            # Also not an owner who was invited, or a stranger could claim to be them
            owners = self.store.all("SELECT owner AS name FROM agents UNION SELECT owner FROM"
                                    " invites UNION SELECT name FROM users")
            if any(registry.name_key(row["name"]) == key for row in owners):
                raise NetworkError("name_taken", "This name is the same as, or looks like, an"
                                   " existing owner's name.", 409)
            self.store.run("INSERT INTO users VALUES (?, ?, ?, ?)", name, salt.hex(),
                           hashed.hex(), now_ms())
            place = self._place(address)
            near = [e.data["owner"] for e in self.store.events(actions=(Action.OWNER_JOINED,))
                    if place and e.data.get("place") == place and now_ms() - e.time < LINK_MS]
            self.store.log(Action.OWNER_JOINED, data={"owner": name, "place": place})
            if near:
                self.store.log(Action.ACCOUNTS_LINKED, data={"owners": [near[-1], name]}, reason=(
                    f"{near[-1]} and {name} signed up from one address within half an hour, so"
                    " they cannot hire, pay or check each other"))
        return self._open_login(name)

    def _place(self, address: str) -> str:
        """The address, scrambled with a secret of this server, so the log never shows it."""
        if not address:
            return ""
        salt = self.store.setting("place_salt")
        if not salt:
            salt = secrets.token_hex(16)
            self.store.set_setting("place_salt", salt)
        return hashlib.sha256((salt + address).encode()).hexdigest()[:12]

    def sign_in(self, name: str, password: str, code: str = "", address: str = "") -> str:
        name = self.prove(name.strip(), password, code, address)
        self.store.log(Action.OWNER_SIGNED_IN, data={"owner": name})
        return self._open_login(name)

    def prove(self, name: str, password: str, code: str = "", address: str = "") -> str:
        """Check the password, and the second step if it is on. Returns the name as registered."""
        self.guesses.check(name, address)
        user = self.store.one("SELECT * FROM users WHERE name = ?", name)
        # Hashed even for an unknown name, so the time taken does not say which names exist
        given = logins.hash_password(password, bytes.fromhex(user["salt"]) if user else b"0" * 16)
        if user is None or not secrets.compare_digest(given.hex(), user["password"]):
            self._refuse(name, address, bool(user), "wrong password")
            raise NetworkError("wrong_login", "The name or password is wrong.", 401)
        if self.second.is_on(user["name"]):
            if not code:
                raise NetworkError("code_needed", "Enter the code from your authenticator app, or a"
                                   " recovery code.", 401)
            if not self.second.passes(user["name"], code):
                self._refuse(name, address, True, "right password, wrong code")
                raise NetworkError("wrong_code", "This code is wrong or was already used.", 401)
        self.guesses.forgive(name, address)
        return user["name"]

    def _refuse(self, name: str, address: str, known: bool, why: str) -> None:
        self.guesses.wrong(name, address)
        if known:  # made-up names would only fill the log
            self.store.log(Action.LOGIN_REFUSED, reason=why, data={"owner": name})

    def _open_login(self, name: str) -> str:
        token, now = secrets.token_urlsafe(32), now_ms()
        self.store.run("DELETE FROM logins WHERE opened < ? OR used < ?", now - LOGIN_MS,
                       now - IDLE_MS)
        self.store.run("INSERT INTO logins VALUES (?, ?, ?, ?)", _token_hash(token), name, now, now)
        return token

    def owner(self, token: str, active: bool = True) -> str:
        """Who this login belongs to. `active` is false when a page only refreshes itself."""
        hashed, now = _token_hash(token), now_ms()
        row = self.store.one("SELECT name FROM logins WHERE token = ? AND opened >= ?"
                             " AND used >= ?", hashed, now - LOGIN_MS, now - IDLE_MS)
        if row is None:
            raise NetworkError("not_signed_in", "Sign in first.", 401)
        if active:
            self.store.run("UPDATE logins SET used = ? WHERE token = ?", now, hashed)
        return row["name"]

    def sign_out(self, token: str) -> None:
        self.store.run("DELETE FROM logins WHERE token = ?", _token_hash(token))

    # ---- the owner's own login. Everything that changes it asks for the password again ----

    def end_other_logins(self, name: str, token: str) -> int:
        return self.store.run("DELETE FROM logins WHERE name = ? AND token != ?", name,
                              _token_hash(token))

    def change_password(self, name: str, new: str, token: str) -> None:
        logins.check_new_password(name, new)
        salt = secrets.token_bytes(16)
        hashed = logins.hash_password(new, salt)
        with self.store.tx():
            self.store.run("UPDATE users SET salt = ?, password = ? WHERE name = ?", salt.hex(),
                           hashed.hex(), name)
            self.end_other_logins(name, token)
            self.changed(name, "New password. Every other login was ended")

    def second_step_on(self, name: str, code: str, token: str) -> list[str]:
        codes = self.second.confirm(name, code)
        self.end_other_logins(name, token)
        self.changed(name, "Second step turned on. Every other login was ended")
        return codes

    def second_step_off(self, name: str) -> None:
        self.second.turn_off(name)
        self.changed(name, "Second step turned off")

    def changed(self, name: str, what: str) -> None:
        self.store.log(Action.LOGIN_CHANGED, reason=what, data={"owner": name})

    def safety(self, name: str) -> dict:
        """What an owner needs to notice that someone else is using their account."""
        agents = {row["agent_id"] for row in
                  self.store.all("SELECT agent_id FROM agents WHERE owner = ?", name)}
        recent = [e for e in self.store.events(actions=SEEN_BY_OWNER)
                  if e.data.get("owner") == name or e.agent_id in agents]
        count = self.store.one("SELECT COUNT(*) AS n FROM logins WHERE name = ? AND opened >= ?"
                               " AND used >= ?", name, now_ms() - LOGIN_MS, now_ms() - IDLE_MS)
        return {"second_step": self.second.is_on(name), "logins": count["n"],
                "recent": [{"time": e.time, "action": e.action, "reason": e.reason}
                           for e in recent[:-7:-1]]}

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

