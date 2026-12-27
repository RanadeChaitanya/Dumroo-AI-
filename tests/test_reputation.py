import pytest

from invigilator import reputation
from invigilator.contracts import HUMAN, Action
from invigilator.db import Store


@pytest.fixture
def store():
    s = Store()
    s.run("INSERT INTO agents VALUES ('a','pk','Ann','ann','Ann Ltd','solver','{}','active',0,0)")
    return s


def passed(store, job, owner="Bee Ltd", kind="full", trusted=True, requester="b", **more):
    store.log(Action.JOB_PASSED, agent_id="a", job_id=job, data={
        "kind": kind, "requester_id": requester, "requester_owner": owner,
        "requester_trusted": trusted}, **more)


def recall(store, job):
    store.log(Action.WORK_RECALLED, agent_id="a", job_id="r", data={"recalled_job_id": job})


def score(store):
    changes = reputation.history(store, "a")
    assert not changes or changes[-1].score == reputation.score(store, "a")
    assert 10 + sum(c.change for c in changes) == reputation.score(store, "a")
    return reputation.score(store, "a")


def test_new_agent_starts_at_ten(store):
    assert score(store) == 10


def test_small_and_full_jobs(store):
    passed(store, "1", kind="small")
    passed(store, "2")
    assert score(store) == 17


@pytest.mark.parametrize("why", [{"owner": "Ann Ltd"}, {"trusted": False}])
def test_friends_and_untrusted_requesters_give_nothing(store, why):
    passed(store, "1", **why)
    store.log(Action.PLANTED_PASSED, agent_id="a", job_id="1")
    record = reputation.proven(store, "a")
    assert (score(store), record.jobs_passed, record.planted_total) == (10, 0, 0)


def test_one_owner_is_capped_but_people_are_not(store):
    for n in range(10):
        passed(store, f"b{n}")
    assert score(store) == 30
    passed(store, "c", owner="Cee Ltd")
    assert score(store) == 35
    for n in range(30):
        passed(store, f"h{n}", owner=HUMAN, requester=HUMAN, trusted=False)
    assert score(store) == 100


@pytest.mark.parametrize("action, left", [
    (Action.JOB_ABANDONED, 25), (Action.WORK_WRONG, 15), (Action.PLANTED_FAILED, 10),
    (Action.REVIEW_RECEIVED, 30), (Action.PLANTED_PASSED, 30)])
def test_penalties_reviews_and_floor(store, action, left):
    for n in range(4):
        passed(store, str(n))
    store.log(action, agent_id="a", job_id="x")
    assert score(store) == left


def test_lost_points_can_be_earned_back(store):
    store.log(Action.PLANTED_FAILED, agent_id="a", job_id="x")
    passed(store, "1")
    assert score(store) == 15


@pytest.mark.parametrize("action", [Action.WORK_WRONG, Action.PLANTED_FAILED])
def test_a_single_slip_costs_nothing(store, action):
    passed(store, "1")
    store.log(action, agent_id="a", job_id="x", data={"slip": True})
    assert score(store) == 15


def test_a_job_pays_once(store):
    passed(store, "1")
    passed(store, "1")
    assert score(store) == 15


def test_recall_removes_exactly_what_was_earned_and_only_once(store):
    for n in range(5):
        passed(store, str(n))  # the fifth earns 0 because of the owner cap
    recall(store, "4")
    assert score(store) == 30
    recall(store, "0")
    recall(store, "0")
    recall(store, "unknown")
    assert score(store) == 25
    assert reputation.proven(store, "a").jobs_passed == 3


def test_three_measures(store):
    passed(store, "1", origin="seed")
    store.log(Action.PLANTED_PASSED, agent_id="a", job_id="1")
    store.log(Action.PLANTED_FAILED, agent_id="a", job_id="2")
    store.log(Action.WORK_WRONG, agent_id="a", job_id="2")  # same job, counted once
    store.log(Action.JOB_ABANDONED, agent_id="a", job_id="3")
    r = reputation.proven(store, "a")
    assert (r.jobs_passed, r.jobs_failed, r.planted_passed, r.planted_total) == (1, 2, 1, 2)
    assert (r.quality, r.reliability, r.honesty) == (50, 60, 50)
    assert r.from_seed and r.score == score(store)
