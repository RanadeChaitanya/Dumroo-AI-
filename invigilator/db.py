"""SQLite storage. One connection guarded by a lock; the event log is append-only."""
import hashlib
import json
import sqlite3
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from invigilator.contracts import Action, Event

SCHEMA = """
CREATE TABLE IF NOT EXISTS invites (
  code TEXT PRIMARY KEY, owner TEXT NOT NULL, uses_left INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS challenges (
  challenge_id TEXT PRIMARY KEY, challenge TEXT NOT NULL, public_key TEXT NOT NULL,
  invite TEXT NOT NULL, claim TEXT NOT NULL, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS agents (
  agent_id TEXT PRIMARY KEY, public_key TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
  name_key TEXT NOT NULL UNIQUE, owner TEXT NOT NULL, role TEXT NOT NULL,
  claim TEXT NOT NULL, status TEXT NOT NULL, joined INTEGER NOT NULL,
  last_seen INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS users (
  name TEXT PRIMARY KEY, salt TEXT NOT NULL, password TEXT NOT NULL, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS logins (
  token TEXT PRIMARY KEY, name TEXT NOT NULL REFERENCES users, opened INTEGER NOT NULL,
  used INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS guesses (key TEXT NOT NULL, time INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS guesses_key ON guesses(key);
CREATE TABLE IF NOT EXISTS second_steps (
  name TEXT PRIMARY KEY REFERENCES users, secret TEXT NOT NULL, confirmed INTEGER NOT NULL,
  last_step INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS recovery_codes (name TEXT NOT NULL, code TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS waiting (
  code TEXT PRIMARY KEY, public_key TEXT NOT NULL UNIQUE, claim TEXT NOT NULL,
  expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS nonces (
  sender TEXT NOT NULL, nonce TEXT NOT NULL, time INTEGER NOT NULL,
  PRIMARY KEY (sender, nonce));
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY, recipient TEXT NOT NULL, sender TEXT NOT NULL,
  type TEXT NOT NULL, job_id TEXT NOT NULL, body TEXT NOT NULL,
  time INTEGER NOT NULL, delivered INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS papers (
  paper_id TEXT PRIMARY KEY, topic TEXT NOT NULL, school_class INTEGER NOT NULL,
  count INTEGER NOT NULL, status TEXT NOT NULL, rounds INTEGER NOT NULL DEFAULT 0,
  created INTEGER NOT NULL, released INTEGER,
  skills TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS questions (
  question_id TEXT PRIMARY KEY, paper_id TEXT NOT NULL REFERENCES papers,
  position INTEGER NOT NULL, version INTEGER NOT NULL DEFAULT 1, text TEXT NOT NULL,
  answer TEXT NOT NULL, formula TEXT NOT NULL, topic TEXT NOT NULL, marks INTEGER NOT NULL,
  status TEXT NOT NULL, setter_job TEXT NOT NULL, solver_job TEXT NOT NULL DEFAULT '',
  syllabus_job TEXT NOT NULL DEFAULT '', solver_answer TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS partner_requests (
  request_id TEXT PRIMARY KEY, paper_id TEXT NOT NULL, setter_id TEXT NOT NULL,
  role TEXT NOT NULL, shortlist TEXT NOT NULL, used INTEGER NOT NULL DEFAULT 0,
  created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS jobs (
  job_id TEXT PRIMARY KEY, paper_id TEXT NOT NULL, role TEXT NOT NULL, kind TEXT NOT NULL,
  requester_id TEXT NOT NULL, agent_id TEXT NOT NULL, status TEXT NOT NULL,
  payload TEXT NOT NULL, secret TEXT NOT NULL DEFAULT '{}', result TEXT NOT NULL DEFAULT '{}',
  created INTEGER NOT NULL, deadline INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS ai_calls (
  id INTEGER PRIMARY KEY, time INTEGER NOT NULL, agent_id TEXT NOT NULL, job_id TEXT NOT NULL,
  model TEXT NOT NULL, mode TEXT NOT NULL, prompt_version TEXT NOT NULL,
  latency_ms INTEGER NOT NULL, tokens_in INTEGER NOT NULL, tokens_out INTEGER NOT NULL,
  error TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS discussions (
  job_id TEXT PRIMARY KEY, paper_id TEXT NOT NULL, stage TEXT NOT NULL,
  deadline INTEGER NOT NULL, topics TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS openings (
  opening_id TEXT PRIMARY KEY, setter_job TEXT NOT NULL, role TEXT NOT NULL, part TEXT NOT NULL,
  shown_to TEXT NOT NULL, closes INTEGER NOT NULL, open INTEGER NOT NULL, replies TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS old_keys (public_key TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS key_trail (public_key TEXT PRIMARY KEY, agent_id TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS key_codes (
  code TEXT PRIMARY KEY, agent_id TEXT NOT NULL UNIQUE, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, time INTEGER NOT NULL, action TEXT NOT NULL,
  agent_id TEXT NOT NULL, paper_id TEXT NOT NULL, job_id TEXT NOT NULL,
  question_id TEXT NOT NULL, reason TEXT NOT NULL, data TEXT NOT NULL, origin TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS event_hashes (seq INTEGER PRIMARY KEY, hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs (
  agent_id TEXT NOT NULL, run TEXT NOT NULL, PRIMARY KEY (agent_id, run));
CREATE TABLE IF NOT EXISTS rival_runs (
  agent_id TEXT PRIMARY KEY, run TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS events_agent ON events(agent_id);
CREATE INDEX IF NOT EXISTS events_paper ON events(paper_id);
CREATE INDEX IF NOT EXISTS messages_inbox ON messages(recipient, delivered);
CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events
  BEGIN SELECT RAISE(ABORT, 'the event log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events
  BEGIN SELECT RAISE(ABORT, 'the event log is append-only'); END;
"""


def now_ms() -> int:
    return time.time_ns() // 1_000_000


def _link(previous: str, event: Event) -> str:
    return hashlib.sha256((previous + event.model_dump_json()).encode()).hexdigest()


class Store:
    def __init__(self, path: str | Path = ":memory:"):
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        # Without these every save waits for the disk, and all requests queue behind it. A power cut
        # can lose the last few saves, but cannot damage the file.
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.execute("PRAGMA synchronous = NORMAL")
        self._conn.executescript(SCHEMA)
        self._lock = threading.RLock()
        self._depth = 0

    @contextmanager
    def tx(self) -> Iterator[None]:
        """All-or-nothing changes. Nested blocks join the outer one."""
        with self._lock:
            outermost = self._depth == 0
            if outermost:
                self._conn.execute("BEGIN IMMEDIATE")
            self._depth += 1
            try:
                yield
            except BaseException:
                if outermost:
                    self._conn.execute("ROLLBACK")
                raise
            else:
                if outermost:
                    self._conn.execute("COMMIT")
            finally:
                self._depth -= 1

    def run(self, sql: str, *args) -> int:
        """Execute a change and return the number of rows it touched."""
        with self._lock:
            return self._conn.execute(sql, args).rowcount

    def one(self, sql: str, *args) -> sqlite3.Row | None:
        with self._lock:
            return self._conn.execute(sql, args).fetchone()

    def all(self, sql: str, *args) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, args).fetchall()

    def log(self, action: Action, *, time: int | None = None, **fields) -> Event:
        """Append one event. `fields` are the other Event fields."""
        event = Event(time=now_ms() if time is None else time, action=action, **fields)
        with self.tx():
            cursor = self._conn.execute(
                "INSERT INTO events (time, action, agent_id, paper_id, job_id, question_id,"
                " reason, data, origin) VALUES (?,?,?,?,?,?,?,?,?)",
                (event.time, event.action, event.agent_id, event.paper_id, event.job_id,
                 event.question_id, event.reason, json.dumps(event.data), event.origin),
            )
            event.seq = cursor.lastrowid
            last = self.one("SELECT hash FROM event_hashes ORDER BY seq DESC LIMIT 1")
            self.run("INSERT INTO event_hashes VALUES (?, ?)", event.seq,
                     _link(last["hash"] if last else "", event))
        return event

    def check_log(self) -> tuple[int, str]:
        """Return (first event that was changed or removed, or 0, and the newest link).

        Each link covers its event and the link before it. Someone who rewrites the whole chain
        ends on a different newest link, so keep a copy of that one elsewhere.
        """
        with self._lock:
            links = self.all("SELECT * FROM event_hashes ORDER BY seq")
            events = {e.seq: e for e in self.events(limit=-1)}
        previous = ""
        for number, link in enumerate(links, start=1):
            event = events.pop(number, None)
            if link["seq"] != number or event is None or link["hash"] != _link(previous, event):
                return number, links[-1]["hash"]
            previous = link["hash"]
        return min(events, default=0), previous

    def events(self, *, after: int = 0, agent_id: str = "", paper_id: str = "",
               actions: tuple[Action, ...] = (), limit: int = 100_000) -> list[Event]:
        where, values = ["seq > ?"], [after]
        for column, value in (("agent_id", agent_id), ("paper_id", paper_id)):
            if value:
                where.append(f"{column} = ?")
                values.append(value)
        if actions:
            where.append(f"action IN ({', '.join('?' * len(actions))})")
            values += actions
        rows = self.all(f"SELECT * FROM events WHERE {' AND '.join(where)} ORDER BY seq LIMIT ?",
                        *values, limit)
        return [Event(**{**dict(r), "data": json.loads(r["data"])}) for r in rows]

    def setting(self, key: str, default: str = "") -> str:
        row = self.one("SELECT value FROM settings WHERE key = ?", key)
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        self.run("INSERT INTO settings VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = ?",
                 key, value, value)

    def close(self) -> None:
        self._conn.close()
