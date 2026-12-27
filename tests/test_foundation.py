import sqlite3

import pytest
from pydantic import ValidationError

from invigilator.contracts import Action, BlindQuestion, Envelope
from invigilator.db import Store


def test_log_round_trip_and_filters():
    store = Store()
    store.log(Action.JOINED, agent_id="a", data={"x": 1})
    store.log(Action.JOINED, agent_id="b")
    assert [e.data for e in store.events(agent_id="a")] == [{"x": 1}]
    assert [e.agent_id for e in store.events(after=1)] == ["b"]


@pytest.mark.parametrize("sql", ["DELETE FROM events", "UPDATE events SET reason = 'x'"])
def test_event_log_cannot_be_rewritten(sql):
    store = Store()
    store.log(Action.JOINED, agent_id="a")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        store.run(sql)


def test_failed_transaction_leaves_nothing_behind():
    store = Store()
    with pytest.raises(RuntimeError), store.tx():
        store.set_setting("k", "v")
        with store.tx():
            store.log(Action.JOINED, agent_id="a")
        raise RuntimeError
    assert store.setting("k") == "" and store.events() == []


def test_a_solver_question_cannot_carry_an_answer():
    with pytest.raises(ValidationError):
        BlindQuestion(qid="q", text="What is 10% of 50?", answer="5")


def test_messages_refuse_unknown_fields():
    with pytest.raises(ValidationError):
        Envelope(sender="a", recipient="b", type="ACCEPT", time=1, nonce="n" * 16, admin=True)


@pytest.mark.parametrize("damage, first_bad", [
    ("UPDATE events SET reason = 'x' WHERE seq = 3", 3),
    ("DELETE FROM events WHERE seq = 2", 2), ("DELETE FROM events WHERE seq = 5", 5),
    ("INSERT INTO events SELECT 6, time, action, agent_id, paper_id, job_id, question_id, reason,"
     " data, origin FROM events WHERE seq = 1", 6)])
def test_tampering_with_the_log_is_noticed(damage, first_bad):
    store = Store()
    for n in range(5):
        store.log(Action.JOINED, agent_id=str(n))
    assert store.check_log()[0] == 0
    store.run("DROP TRIGGER events_no_update")
    store.run("DROP TRIGGER events_no_delete")
    store.run(damage)
    assert store.check_log()[0] == first_bad
