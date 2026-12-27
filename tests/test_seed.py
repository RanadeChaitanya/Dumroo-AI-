import pytest

from invigilator import crypto, registry, reputation, seed
from invigilator.contracts import CardClaim
from invigilator.db import Store


def join(store, name, owner, role):
    key = crypto.new_private_key()
    claim = CardClaim(name=name, role=role, description="", skills=["maths"], classes=[8],
                      model="m")
    begun = registry.begin_join(store, crypto.public_key(key),
                                registry.create_invite(store, owner), claim)
    proof = crypto.sign(key, registry.JOIN_PREFIX + begun["challenge"].encode())
    return registry.confirm_join(store, begun["challenge_id"], proof)


@pytest.mark.parametrize(("name", "score"), [
    ("PaperSetter", 75), ("MathSolver", 80), ("SyllabusDesk", 70), ("LazySolver", 90),
    ("BackupSolver", 50)])
def test_sample_scores_and_no_double_seeding(name, score):
    store, profile = Store(), seed.PROFILES[name]
    agent_id = join(store, name, profile["owner"], profile["role"])
    seed.add_history(store, agent_id)
    count = len(store.events())
    seed.add_history(store, agent_id)
    assert len(store.events()) == count
    record = reputation.proven(store, agent_id)
    assert (record.score, record.from_seed) == (score, True)
    assert record.jobs_passed == sum(profile["passed"].values())


def test_owners_differ_and_a_copied_name_gets_nothing():
    assert len({p["owner"] for p in seed.PROFILES.values()}) == len(seed.PROFILES)
    store = Store()
    agent_id = join(store, "MathSolver", "Someone Else", "solver")
    seed.add_history(store, agent_id)
    assert reputation.score(store, agent_id) == 10
