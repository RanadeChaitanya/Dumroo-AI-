"""Owners: signing in, approving a key, and staying away from everyone else's agents."""
import copy
import json

import httpx
import pytest

from agents.solver import Solver
from invigilator import crypto, share
from invigilator.contracts import Action, Receipt
from invigilator.db import Store
from invigilator.receipts import Receipts
from tests.test_app import OPERATOR, WHY, join, refused, serve

MADE_UP = "made-up-for-tests"


@pytest.fixture
def server():
    return serve(Store())


def account(server, name="Asha Rao", route="sign-up", password=MADE_UP):
    return server.post(f"/api/account/{route}", json={"name": name, "password": password})


def signed_in(server, name="Asha Rao") -> dict[str, str]:
    return {"X-Owner-Token": account(server, name).json()["token"]}


def bring(server, owner: dict, name="Brought") -> Solver:
    def approve(_):
        reply = server.post("/api/me/approve", json={
            "code": agent.waiting_code, "password": MADE_UP},
                            headers=owner)
        assert reply.is_success, reply.text

    agent = Solver(name, server, sleep=approve)
    agent.join()
    return agent


def test_passwords_and_tokens_are_never_stored_as_they_are(server):
    token = account(server).json()["token"]
    kept = json.dumps([[tuple(r) for r in server.app.state.store.all(f"SELECT * FROM {table}")]
                       for table in ("users", "logins", "events")])
    assert MADE_UP not in kept and token not in kept


def test_signing_in_needs_the_right_password_and_locks_after_five_tries(server):
    account(server)
    assert account(server, route="sign-in").is_success
    unknown = account(server, "Nobody Here", "sign-in")
    wrong = account(server, route="sign-in", password="wrong-wrong")
    assert unknown.status_code == wrong.status_code == 401 and unknown.json() == wrong.json()
    for _ in range(4):
        account(server, route="sign-in", password="wrong-wrong")
    assert account(server, route="sign-in").json()["code"] == "too_many_tries"


@pytest.mark.parametrize("name", ["Asha Rao", "asha rao", "Asha Ra0", "human", "Solver One Ltd",
                                  "Аsha"])
def test_an_owner_cannot_look_like_someone_else(server, name):
    account(server)
    join(server, Solver, "Solver One")
    assert account(server, name).status_code in (400, 409)


@pytest.mark.parametrize(("method", "path"), [
    ("GET", "/api/me"), ("POST", "/api/me/waiting"), ("POST", "/api/me/approve"),
    ("POST", "/api/me/sign-out"), ("POST", "/api/me/agents/x/pause"),
    ("POST", "/api/me/agents/x/resume"), ("POST", "/api/me/agents/x/audition"),
    ("POST", "/api/me/agents/x/new-key"), ("POST", "/api/me/password"),
    ("POST", "/api/me/second-step"), ("POST", "/api/me/second-step/on"),
    ("POST", "/api/me/second-step/off"), ("POST", "/api/me/sign-out-others")])
def test_owner_routes_need_a_login(server, method, path):
    signed_in(server)
    body = {"code": "x"} if path.endswith(("waiting", "approve", "/on")) else {}
    if path.endswith(("approve", "new-key", "password", "step", "off")):
        body |= {"password": "x"} | ({"new_password": "x"} if path.endswith("/password") else {})
    for headers in ({}, {"X-Owner-Token": "wrong"}, OPERATOR):
        reply = server.request(method, path, json=body, headers=headers)
        assert (reply.status_code, reply.json()["code"]) == (401, "not_signed_in")


def test_a_brought_agent_starts_from_nothing_under_its_owners_name(server):
    owner = signed_in(server)
    agent = bring(server, owner)
    assert agent.poll() == []
    [mine] = server.get("/api/me", headers=owner).json()["agents"]
    assert mine["agent"]["owner"] == "Asha Rao" and mine["agent"]["proven"]["score"] == 10
    assert not any(skill["verified"] for skill in mine["agent"]["skills"])


def test_a_code_works_once_and_shows_the_card_first(server):
    owner, codes = signed_in(server), []

    def look_then_approve(_):
        codes.append(agent.waiting_code)
        card = server.post("/api/me/waiting", json={"code": codes[0].lower()}, headers=owner)
        assert card.json()["claim"]["name"] == "Once" and card.json()["agent_id"] == agent.agent_id
        server.post("/api/me/approve", json={"code": codes[0], "password": MADE_UP},
                    headers=owner)

    agent = Solver("Once", server, sleep=look_then_approve)
    agent.join()
    again = server.post("/api/me/approve", json={"code": codes[0], "password": MADE_UP},
                    headers=owner)
    assert again.json()["code"] == "unknown_code"


def test_an_agent_nobody_approves_does_not_join(server):
    def expire(_):
        server.app.state.store.run("UPDATE waiting SET expires = 0")

    assert refused(Solver("Alone", server, sleep=expire).join) == "unknown_sender"


def test_owners_control_only_their_own_agents(server):
    asha, dev = signed_in(server), signed_in(server, "Dev Shah")
    agent = bring(server, asha)
    path = f"/api/me/agents/{agent.agent_id}"
    for action in ("pause", "resume", "audition"):
        assert server.post(f"{path}/{action}", headers=dev).json()["code"] == "not_yours"
    assert server.get("/api/me", headers=dev).json()["agents"] == []
    assert server.post(f"{path}/pause", headers=asha).is_success
    assert refused(agent.poll) == "agent_blocked"
    assert server.post(f"{path}/resume", headers=asha).is_success and agent.poll() == []
    # The operator's stop is not the owner's to undo
    server.post(f"/api/agents/{agent.agent_id}/stop", json=WHY, headers=OPERATOR)
    assert server.post(f"{path}/resume", headers=asha).json()["code"] == "not_your_stop"


def test_an_owner_can_have_five_agents(server):
    owner = signed_in(server)
    for n in range(5):
        bring(server, owner, f"Helper {n + 1}")
    with pytest.raises(AssertionError, match="too_many_agents"):
        bring(server, owner, "Helper 6")


def test_the_shared_address_uses_a_valid_certificate_and_refuses_the_operator(tmp_path):
    import socket
    import ssl
    import time

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    public = share.serve(serve(Store()).app, "127.0.0.1", tmp_path, port)
    assert [f.name for f in tmp_path.iterdir()] == [public.name]
    assert b"PRIVATE" not in public.read_bytes()
    trust = ssl.create_default_context(cafile=public)
    with httpx.Client(base_url=f"https://127.0.0.1:{port}", verify=trust,
                      trust_env=False) as client:
        for _ in range(50):
            try:
                assert client.get("/owner.html").status_code in (200, 404)
                break
            except httpx.ConnectError:
                time.sleep(0.1)
        assert client.get("/api/state", headers=OPERATOR).json()["code"] == "local_only"
        assert account(client).is_success


# ---- receipts ----

def test_agents_collect_receipts_that_expose_a_rewritten_log(server):
    solver, store = join(server, Solver, "Solver One"), server.app.state.store
    solver.poll()
    store.log(Action.SPOT_CHECK, reason="something new")
    solver.poll()
    assert [r.seq for r in solver.receipts] == [2, 3] and not solver.log_changed
    store.run("UPDATE event_hashes SET hash = 'rebuilt' WHERE seq >= 2")
    solver.poll()
    solver.poll()
    assert solver.log_changed
    assert sum(e.action == Action.LOG_MISMATCH for e in store.events()) == 1
    check = server.get("/api/log-check", headers=OPERATOR).json()
    assert check["holders"][solver.agent_id]["fits"] is False


def test_an_agent_cannot_accuse_the_network_with_a_receipt_it_made_up(server):
    solver, store = join(server, Solver, "Solver One"), server.app.state.store
    fake = crypto.sign_receipt(crypto.new_private_key(), Receipt(seq=1, hash="lie", time=1))
    for shown in (fake.model_dump(), {"seq": 1}, "rubbish", None):
        reply = server.post("/api/inbox", json=solver.seal("POLL", {"receipt": shown}))
        assert reply.is_success and reply.json()["log_now"] is None
    assert not any(e.action == Action.LOG_MISMATCH for e in store.events())


def test_a_cut_off_log_is_noticed_too():
    store = Store()
    store.log(Action.SPOT_CHECK)
    receipts = Receipts(store)
    kept = receipts.issue()
    store.run("DELETE FROM event_hashes")
    assert receipts.check("a", kept) == {"seq": 1, "hash": ""}
    assert receipts.holders["a"]["fits"] is False


def test_an_owner_can_replace_a_stolen_key_and_keep_the_record(server):
    owner, stranger = signed_in(server), signed_in(server, "Dev Shah")
    agent = bring(server, owner)
    thief = copy.copy(agent)
    thief._run = "a-different-program"
    agent.poll()
    assert refused(thief.poll) == "wait_for_other"  # it reads nothing while the agent is here
    assert refused(agent.poll) == "key_in_two_places"
    path, proof = f"/api/me/agents/{agent.agent_id}/new-key", {"password": MADE_UP}
    assert server.post(path, json=proof).json()["code"] == "not_signed_in"
    assert server.post(path, json=proof, headers=stranger).json()["code"] == "not_yours"
    wrong = server.post(path, json={"password": "a guess"}, headers=owner)
    assert wrong.json()["code"] == "wrong_login"  # a stolen login is not enough
    code = server.post(path, json=proof, headers=owner).json()["code"]

    assert refused(thief.join, code) == "key_in_use"  # the old key cannot take the new place
    fresh = Solver("Brought", server)
    fresh.join(code)
    assert fresh.agent_id == agent.agent_id and fresh.poll() == []
    assert refused(thief.poll) == "bad_signature"
    assert refused(Solver("Another", server).join, code) == "bad_invite"  # it works once
    [mine] = server.get("/api/me", headers=owner).json()["agents"]
    assert mine["agent"]["status"] == "active"


def test_a_new_key_does_not_undo_the_operators_stop(server):
    owner = signed_in(server)
    agent = bring(server, owner)
    server.post(f"/api/agents/{agent.agent_id}/stop", json=WHY, headers=OPERATOR)
    code = server.post(f"/api/me/agents/{agent.agent_id}/new-key", headers=owner,
                       json={"password": MADE_UP}).json()["code"]
    fresh = Solver("Brought", server)
    fresh.join(code)
    assert refused(fresh.poll) == "agent_blocked"


def test_opening_many_accounts_quickly_is_refused(server):
    replies = [account(server, f"Owner number {n}") for n in range(12)]
    assert [r.is_success for r in replies] == [True] * 10 + [False] * 2
    assert replies[-1].json()["code"] == "too_fast"


def test_many_agents_asking_to_join_without_an_invite_are_slowed_down(server):
    def ask(n):
        return server.post("/api/join", json={
            "public_key": crypto.public_key(crypto.new_private_key()),
            "claim": Solver(f"Crowd {n}", server).claim.model_dump(mode="json")})

    codes = [ask(n).status_code for n in range(21)]
    assert codes == [200] * 20 + [429]
