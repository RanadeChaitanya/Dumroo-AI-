"""Someone who controls the database rewrites history and rebuilds every link in the log."""
import json
import sqlite3
import time

from attacks import common
from invigilator.contracts import Event
from invigilator.db import _link
from invigilator.launcher import Session
from invigilator.views import AttackReport

TITLE = "Rewriting the log from inside the database"
TEAM = ("MathSolver", "BackupSolver")
OWN_NETWORK = True  # it damages the log for good, so never let it near a network in use
FORGED = "Nothing to see here"


def rewrite(path) -> int:
    """Change the first live entry, then rebuild all the links as if it had always said that."""
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DROP TRIGGER events_no_update")
        target = db.execute("SELECT MIN(seq) FROM events WHERE action = 'agent_stopped'"
                            ).fetchone()[0]
        db.execute("UPDATE events SET reason = ? WHERE seq = ?", (FORGED, target))
        previous = ""
        for row in db.execute("SELECT * FROM events ORDER BY seq").fetchall():
            previous = _link(previous, Event(**{**dict(row), "data": json.loads(row["data"])}))
            db.execute("UPDATE event_hashes SET hash = ? WHERE seq = ?", (previous, row["seq"]))
        db.execute("COMMIT")
    finally:
        db.close()
    return target


def attack(session: Session) -> AttackReport:
    stopped = common.view(session, "BackupSolver")["agent_id"]
    session.operator.post(f"/api/agents/{stopped}/stop", {"reason": "Caught copying answers"})
    time.sleep(2)  # MathSolver polls, and so receives a receipt that covers that entry
    target = rewrite(session.folder / "network.db")
    # Anything new in the log makes the server hand out receipts for the forged version
    deadline, found = time.monotonic() + 20, []
    while not found and time.monotonic() < deadline:
        time.sleep(0.5)
        found = [e for e in common.events(session, 0) if e["action"] == "log_mismatch"]
    check = session.operator.get("/api/log-check")
    history = session.operator.get(f"/api/agents/{stopped}")["history"]
    forged = any(h["event"]["reason"] == FORGED for h in history)
    fooled = check["first_bad"] == 0
    return common.make_report(
        "rewrite-log", TITLE,
        tried=["Opened the database file directly, as someone who had broken into the server could",
               f"Changed why an agent was stopped (entry {target}), then rebuilt every link after"
               " it"],
        response=["The log's own check " + ("found nothing wrong, because every link fits again"
                                            if fooled else f"failed at {check['first_bad']}"),
                  *(f"MathSolver: {e['reason']}" for e in found[:1]),
                  "An agent noticed, from a copy kept outside the database" if found
                  else "No agent noticed"],
        before=None, after=None, status="active", got_through=(forged and fooled) + (not found),
        of=2, explanation=(
            "Links inside the log cannot stop someone who can rewrite all of them. Receipts can"
            " expose it, because agents keep signed copies outside the server. In this demo every"
            " agent runs on one computer, so it is agents elsewhere that make this strong. They"
            " prove that history was changed, not what it said before, and they cannot undo it."
            if found else "Nobody held a receipt that showed the change."))
