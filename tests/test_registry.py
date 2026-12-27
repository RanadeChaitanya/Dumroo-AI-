import pytest

from invigilator import crypto, registry
from invigilator.contracts import Action, CardClaim, NetworkError
from invigilator.db import Store

NOW = 1_000_000


def claim(name="MathSolver") -> CardClaim:
    return CardClaim(name=name, role="solver", description="Solves", skills=["percentages"],
                     classes=[8], model="test")


def join(store, name="MathSolver", owner="Asha Labs", private=None, now=NOW):
    private = private or crypto.new_private_key()
    invite = registry.create_invite(store, owner)
    step = registry.begin_join(store, crypto.public_key(private), invite, claim(name), now)
    signature = crypto.sign(private, registry.JOIN_PREFIX + step["challenge"].encode())
    return registry.confirm_join(store, step["challenge_id"], signature, now)


@pytest.fixture
def store():
    return Store()


def refused(code):
    return pytest.raises(NetworkError, check=lambda error: error.code == code)


def refusals(store):
    return [e.data["code"] for e in store.events() if e.action == Action.JOIN_REFUSED]


def test_join_takes_the_owner_from_the_invite(store):
    row = registry.get(store, join(store))
    assert (row["owner"], row["status"]) == ("Asha Labs", "active")
    assert registry.is_online(row, NOW + 15_000) and not registry.is_online(row, NOW + 15_001)


@pytest.mark.parametrize("name", ["MathSo1ver", "MATHSOLVER", "Math-Solver", "MathS0lver",
                                  "Math So|ver"])
def test_lookalike_names_are_refused_and_logged(store, name):
    join(store)
    with refused("name_taken"):
        join(store, name, "Someone Else")
    assert refusals(store) == ["name_taken"]


@pytest.mark.parametrize("name", ["\u041cathSolver", "Math\u200bSolver", "Server", "Human", "---"])
def test_other_alphabets_hidden_characters_and_reserved_names_are_refused(store, name):
    with refused("name_not_allowed"):
        join(store, name)


def test_challenge_works_once_and_expires(store):
    private = crypto.new_private_key()
    invite = registry.create_invite(store, "Asha Labs", uses=5)

    def begin():
        step = registry.begin_join(store, crypto.public_key(private), invite, claim(), NOW)
        return step["challenge_id"], crypto.sign(
            private, registry.JOIN_PREFIX + step["challenge"].encode())

    late = begin()
    with refused("bad_challenge"):
        registry.confirm_join(store, *late, NOW + registry.CHALLENGE_MS + 1)
    first = begin()
    registry.confirm_join(store, *first, NOW)
    with refused("bad_challenge"):
        registry.confirm_join(store, *first, NOW)


def test_someone_elses_public_key_cannot_be_used(store):
    victim = crypto.new_private_key()
    invite = registry.create_invite(store, "Thief")
    step = registry.begin_join(store, crypto.public_key(victim), invite, claim(), NOW)
    proof = registry.JOIN_PREFIX + step["challenge"].encode()
    stolen = crypto.sign(crypto.new_private_key(), proof)
    with refused("bad_signature"):
        registry.confirm_join(store, step["challenge_id"], stolen, NOW)
    join(store, private=victim)
    with refused("key_in_use"):
        join(store, "Other", private=victim)


def test_one_invite_cannot_admit_two_agents_at_once(store):
    invite = registry.create_invite(store, "Asha Labs")
    pending = []
    for name in ("First", "Second"):
        private = crypto.new_private_key()
        step = registry.begin_join(store, crypto.public_key(private), invite, claim(name), NOW)
        pending.append((step["challenge_id"], crypto.sign(
            private, registry.JOIN_PREFIX + step["challenge"].encode())))
    registry.confirm_join(store, *pending[0], NOW)
    with refused("bad_invite"):
        registry.confirm_join(store, *pending[1], NOW)
    assert refusals(store) == ["bad_invite"]


def test_suspension_covers_the_owner_and_cannot_be_resumed(store):
    cheat, sibling = join(store, "Cheat", "Bad Co"), join(store, "Sibling", "Bad Co")
    honest = join(store)
    registry.suspend(store, cheat, "Failed two planted questions")
    assert [registry.get(store, a)["status"] for a in (cheat, sibling, honest)] == [
        "suspended", "suspended", "active"]
    with refused("suspended"):
        registry.resume(store, sibling, "please")
    with refused("owner_suspended"):
        join(store, "Fresh Start", "Bad Co")


def test_stop_and_resume(store):
    agent = join(store)
    registry.stop(store, agent, "Checking something")
    assert registry.get(store, agent)["status"] == "stopped"
    registry.resume(store, agent, "All fine")
    assert registry.get(store, agent)["status"] == "active"
