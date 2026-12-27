import pytest

from invigilator import crypto, postoffice, registry
from invigilator.contracts import Action, CardClaim, Envelope, NetworkError
from invigilator.db import Store

NOW = 1_000_000


class Agent:
    def __init__(self, store, name, role):
        self.key = crypto.new_private_key()
        claim = CardClaim(name=name, role=role, description="d", skills=["percentages"],
                          classes=[8], model="test")
        invite = registry.create_invite(store, f"{name} owner")
        step = registry.begin_join(store, crypto.public_key(self.key), invite, claim, NOW)
        proof = crypto.sign(self.key, registry.JOIN_PREFIX + step["challenge"].encode())
        self.id = registry.confirm_join(store, step["challenge_id"], proof, NOW)
        self.count = 0

    def message(self, type="ACCEPT", **changes) -> Envelope:
        self.count += 1
        fields = {"sender": self.id, "recipient": "server", "type": type, "time": NOW,
                  "nonce": f"{self.count:016}"}
        return crypto.seal(self.key, Envelope(**{**fields, **changes}))


@pytest.fixture
def store():
    return Store()


@pytest.fixture
def solver(store):
    return Agent(store, "MathSolver", "solver")


@pytest.fixture
def setter(store):
    return Agent(store, "PaperSetter", "setter")


def refused(code):
    return pytest.raises(NetworkError, check=lambda error: error.code == code)


def blocked(store):
    return [e for e in store.events() if e.action == Action.MESSAGE_BLOCKED]


def add_job(store, agent_id, role):
    store.run("INSERT INTO jobs (job_id, paper_id, role, kind, requester_id, agent_id, status,"
              " payload, created, deadline) VALUES ('job', 'paper', ?, 'full', 'human', ?,"
              " 'working', '{}', 0, 0)", role, agent_id)


def test_genuine_message_is_accepted_and_logged(store, solver):
    assert postoffice.receive(store, solver.message(), NOW)["agent_id"] == solver.id
    assert store.events()[-1].action == Action.MESSAGE_ACCEPTED


def test_forged_message_never_touches_the_real_agents_record(store, solver):
    thief = Agent(store, "Thief", "solver")
    before = store.events(agent_id=solver.id), dict(registry.get(store, solver.id))
    forged = crypto.seal(thief.key, solver.message().model_copy(update={"time": NOW + 5}))
    with refused("bad_signature"):
        postoffice.receive(store, forged, NOW + 5)
    assert (store.events(agent_id=solver.id), dict(registry.get(store, solver.id))) == before
    [event] = blocked(store)
    assert event.agent_id == "" and event.data["claimed_sender"] == solver.id


def test_forging_with_a_joined_key_suspends_the_forger_only(store, solver, setter):
    thief = Agent(store, "Thief", "solver")
    with refused("bad_signature"):
        postoffice.receive(store, thief.message(sender=solver.id), NOW)
    assert registry.get(store, thief.id)["status"] == "suspended"
    assert {registry.get(store, a.id)["status"] for a in (solver, setter)} == {"active"}


@pytest.mark.parametrize("change", ["sender", "body", "nonce"])
def test_nobody_can_be_framed_with_their_own_genuine_message(store, solver, setter, change):
    genuine = setter.message()
    new = {"sender": solver.id, "body": {"x": 1}, "nonce": "z" * 16}[change]
    with refused("bad_signature"):
        postoffice.receive(store, genuine.model_copy(update={change: new}), NOW)
    assert {registry.get(store, a.id)["status"] for a in (solver, setter)} == {"active"}


def test_a_key_that_never_joined_suspends_nobody(store, solver, setter):
    forged = crypto.seal(crypto.new_private_key(), solver.message())
    with refused("bad_signature"):
        postoffice.receive(store, forged, NOW)
    assert {registry.get(store, a.id)["status"] for a in (solver, setter)} == {"active"}


def test_repeated_message_is_refused(store, solver):
    message = solver.message()
    postoffice.receive(store, message, NOW)
    with refused("repeated"):
        postoffice.receive(store, message, NOW + postoffice.WINDOW_MS)
    # its nonce is forgotten only once the message is too old to use
    postoffice.receive(store, solver.message(time=NOW + 70_000), NOW + 70_000)
    with refused("expired"):
        postoffice.receive(store, message, NOW + 70_000)


@pytest.mark.parametrize("offset", [-60_001, 60_001])
def test_time_window_applies_both_ways(store, solver, offset):
    with refused("expired"):
        postoffice.receive(store, solver.message(time=NOW + offset), NOW)


def test_unknown_sender_and_bad_bodies(store, solver):
    with refused("unknown_sender"):
        postoffice.receive(store, solver.message(sender="agent-nobody"), NOW)
    with refused("too_large"):
        postoffice.receive(store, solver.message(body={"x": "a" * 40_000}), NOW)
    unsigned = Envelope(sender=solver.id, recipient="server", type="ACCEPT", time=NOW,
                        nonce="n" * 16, body={"x": float("nan")})
    with refused("bad_body"):
        postoffice.receive(store, unsigned, NOW)
    assert len(blocked(store)) == 3


def test_stopped_agent_and_stopped_network(store, solver, setter):
    registry.stop(store, solver.id, "test")
    with refused("agent_blocked"):
        postoffice.receive(store, solver.message(), NOW)
    store.set_setting("paused", "1")
    with refused("network_stopped"):
        postoffice.receive(store, setter.message(), NOW)
    logged = len(blocked(store))
    with refused("network_stopped"):
        postoffice.receive(store, setter.message("POLL"), NOW)
    assert logged == len(blocked(store)) == 2


def test_permissions(store, solver, setter):
    with refused("no_permission"):
        postoffice.receive(store, solver.message("FIND_PARTNER"), NOW)
    postoffice.receive(store, setter.message("FIND_PARTNER"), NOW)
    with refused("server_only"):
        postoffice.receive(store, setter.message("VERDICT"), NOW)
    add_job(store, solver.id, "solver")
    with refused("not_your_job"):
        postoffice.receive(store, setter.message("RESULT", job_id="job"), NOW)
    postoffice.receive(store, solver.message("RESULT", job_id="job"), NOW)
    assert store.events()[-1].paper_id == "paper"


def test_job_offer_must_be_addressed_to_the_chosen_agent(store, solver, setter):
    offer = {"body": {"agent_id": solver.id}}
    postoffice.receive(store, setter.message("JOB_OFFER", recipient=solver.id, **offer), NOW)
    with refused("wrong_recipient"):
        postoffice.receive(store, setter.message("JOB_OFFER", **offer), NOW)
    with refused("wrong_recipient"):
        postoffice.receive(store, solver.message(recipient=setter.id), NOW)


def test_inbox_delivers_each_message_once(store, solver, setter):
    postoffice.send(store, solver.id, "JOB_OFFER", "job", {"n": 1})
    postoffice.send(store, solver.id, "VERDICT", "job", {"n": 2})
    assert postoffice.collect(store, setter.id) == []
    assert [m["body"]["n"] for m in postoffice.collect(store, solver.id)] == [1, 2]
    assert postoffice.collect(store, solver.id) == []


def test_polls_keep_an_agent_online_without_filling_the_log(store, solver):
    before = len(store.events())
    postoffice.receive(store, solver.message("POLL", time=NOW + 20_000), NOW + 20_000)
    assert len(store.events()) == before
    assert registry.is_online(registry.get(store, solver.id), NOW + 30_000)

def test_two_programs_with_one_key_are_noticed_and_stopped(store, solver):
    def send(run, later=0):
        postoffice.receive(store, solver.message("POLL", run=run, time=NOW + later), NOW + later)

    send("first")
    send("first")
    send("second", 7000)  # a restart after a pause looks like this, so it is allowed
    send("second", 7000)
    with refused("key_in_two_places"):
        send("first", 7000)
    assert registry.get(store, solver.id)["status"] == "stopped"
    registry.resume(store, solver.id, "Checked by its owner")
    send("first")


def test_a_copied_key_gets_nothing_while_the_agent_is_here(store, solver):
    def send(run, later=0):
        postoffice.receive(store, solver.message("POLL", run=run, time=NOW + later), NOW + later)

    send("real")
    with refused("wait_for_other"):
        send("thief", 1000)
    with refused("key_in_two_places"):  # the real one speaks again, so both are alive
        send("real", 2000)


def test_an_agent_at_work_may_be_silent_until_its_deadline(store, solver):
    postoffice.receive(store, solver.message("POLL", run="real"), NOW)
    store.run("PRAGMA foreign_keys = OFF")
    store.run("INSERT INTO jobs VALUES ('j', '', 'solver', 'small', '', ?, 'working', '', '{}',"
              " '{}', 0, ?)", solver.id, NOW + 50_000)
    with refused("wait_for_other"):
        postoffice.receive(store, solver.message("POLL", run="new", time=NOW + 40_000),
                           NOW + 40_000)
    postoffice.receive(store, solver.message("POLL", run="new", time=NOW + 51_000), NOW + 51_000)


@pytest.mark.parametrize("hidden", ["\u200b", "\U000e0041", "\u202e", "\x07"])
def test_text_that_people_cannot_see_is_refused(store, solver, hidden):
    with refused("hidden_text"):
        postoffice.receive(store, solver.message(body={"a": [{"b": f"solve{hidden} this"}]}), NOW)
    postoffice.receive(store, solver.message(body={"a": "₹500 at 20%\nकीमत"}), NOW)


def test_floods_are_cut_off_and_do_not_fill_the_log(store, solver, monkeypatch):
    monkeypatch.setattr(postoffice, "MAX_A_MINUTE", 3)
    for _ in range(3):
        postoffice.receive(store, solver.message("POLL"), NOW)
    before = len(store.events())
    with refused("too_fast"):
        postoffice.receive(store, solver.message("POLL"), NOW)
    forged = solver.message("POLL").model_copy(update={"signature": "x"})
    with refused("bad_signature"):
        postoffice.receive(store, forged, NOW, quiet=True)
    assert len(store.events()) == before
    postoffice.receive(store, solver.message("POLL", time=NOW + 61_000), NOW + 61_000)
