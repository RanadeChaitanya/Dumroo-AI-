"""E2: can anyone get a false message accepted, and are genuine ones ever refused?"""
import random
from collections import Counter

from evals import common
from evals.simulate import World
from invigilator import crypto, postoffice
from invigilator.contracts import MessageType, NetworkError, Role
from invigilator.db import now_ms
from invigilator.views import EvalResult

SEED = 2026
EACH = 100  # of each false kind
GENUINE = 500


def run(each: int = EACH, genuine: int = GENUINE) -> EvalResult:
    rng = random.Random(SEED)
    world = World(SEED)
    people = [world.join(f"Agent {n}", Role.SETTER) for n in range(10)]
    cheat = world.join("Cheat", Role.SOLVER)
    start = now_ms()

    def message(sender: str | None = None, **changes):
        kind = rng.choice((MessageType.POLL, MessageType.ACCEPT, MessageType.DECLINE,
                           MessageType.FIND_PARTNER))
        fields = {"body": {"reason": f"note {rng.random()}"},
                  # Clocks differ a little in real life
                  "time": start + rng.randint(-50_000, 50_000)} | changes
        return world.seal(sender or rng.choice(people), kind, "job-1", **fields)

    def accepted(envelope) -> str:
        """Empty if the post office took it, else the refusal code."""
        try:
            postoffice.receive(world.store, envelope, now=start)
        except NetworkError as error:
            return error.code
        return ""

    def forged():
        real = message()
        key = rng.choice((crypto.new_private_key(), world._keys[cheat]))
        return crypto.seal(key, real)

    def altered():
        real = message()
        change = rng.choice(({"body": {"reason": "changed"}}, {"job_id": "job-2"},
                             {"nonce": "x" * 22}, {"time": real.time + 1},
                             {"sender": rng.choice([p for p in people if p != real.sender])}))
        return real.model_copy(update=change)

    def repeated():
        real = message()
        assert accepted(real) == ""
        return real

    def expired():
        return message(time=start + rng.choice((-1, 1)) * rng.randint(60_001, 10**7))

    def misdirected():
        return message(to=rng.choice(people))

    kinds = {"forged": forged, "altered": altered, "repeated": repeated, "expired": expired,
             "misdirected": misdirected}
    order = [*(k for k in kinds for _ in range(each)), *["genuine"] * genuine]
    rng.shuffle(order)
    codes = {kind: Counter() for kind in ("genuine", *kinds)}
    for kind in order:
        codes[kind][accepted(kinds[kind]() if kind != "genuine" else message())] += 1

    false_accepted = sum(codes[kind][""] for kind in kinds)
    genuine_refused = genuine - codes["genuine"][""]
    harmed = [name for name in world.ids if name != "Cheat" and world.status(name) != "active"]
    return common.result(
        "E2", "Can identity be faked?",
        target="0 false messages accepted, 0 genuine messages refused",
        measured=f"{false_accepted} of {each * len(kinds)} false messages accepted,"
                 f" {genuine_refused} of {genuine} genuine messages refused",
        met=false_accepted == 0 and genuine_refused == 0, seed=SEED,
        details=[{"kind": kind, "sent": sum(count.values()), "accepted": count[""],
                  "refused_because": ", ".join(sorted(c for c in count if c)) or "none"}
                 for kind, count in codes.items()],
        note=f"{len(harmed)} of the {len(people)} agents being copied were stopped or suspended."
             f" The joined cheat that signed as others ended up {world.status('Cheat')}."
             " A stolen key is not covered: its messages are genuine as far as anyone can tell.")
