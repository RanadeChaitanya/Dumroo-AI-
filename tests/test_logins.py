"""Guessing, stealing and changing an owner's login."""
import pytest

from agents.solver import Solver
from attacks import stolen_login
from invigilator import accounts, crypto, logins
from invigilator.contracts import NetworkError
from invigilator.db import Store
from tests.test_accounts import MADE_UP, account, signed_in
from tests.test_app import join, refused, serve

NAME = "Asha Rao"


@pytest.fixture
def server():
    return serve(Store())


def post(server, path, headers=None, **body):
    return server.post(f"/api/{path}", json=body, headers=headers)


def sign_in(server, password=MADE_UP, second=""):
    return post(server, "account/sign-in", name=NAME, password=password, second=second)


def turn_on(server, owner, monkeypatch) -> tuple[str, list[str], list[int]]:
    clock = [1000]
    monkeypatch.setattr(logins, "step_now", lambda: clock[0])
    secret = post(server, "me/second-step", owner, password=MADE_UP).json()["secret"]
    reply = post(server, "me/second-step/on", owner, code=logins.code_at(secret, 1000))
    clock[0] = 1010
    return secret, reply.json()["recovery_codes"], clock


def test_codes_match_the_published_standard():
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # from RFC 6238, for the time 59 and 1111111109
    assert logins.code_at(secret, 59 // 30) == "287082"
    assert logins.code_at(secret, 1111111109 // 30) == "081804"


@pytest.mark.parametrize("password", ["short", "passwordpassword", "Password1234567890",
                                      "asha rao asha rao asha", "aaaaaaaaaaaaaaaaaaaa"])
def test_easy_passwords_are_refused(server, password):
    assert account(server, password=password).json()["code"] == "weak_password"


def test_the_second_step_stops_a_stolen_password_and_a_seen_code(server, monkeypatch):
    owner = signed_in(server)
    secret, recovery, clock = turn_on(server, owner, monkeypatch)
    assert sign_in(server).json()["code"] == "code_needed"
    code = logins.code_at(secret, 1010)
    assert sign_in(server, second=code).is_success
    assert sign_in(server, second=code).json()["code"] == "wrong_code"
    assert sign_in(server, second=recovery[0]).is_success
    assert sign_in(server, second=recovery[0]).json()["code"] == "wrong_code"
    # Taking it off needs both, so a stolen login cannot
    assert post(server, "me/second-step/off", owner, password=MADE_UP).json()["code"] == (
        "code_needed")
    clock[0] += 5
    assert post(server, "me/second-step/off", owner, password=MADE_UP,
                second=logins.code_at(secret, 1015)).is_success
    assert sign_in(server).is_success


def test_it_is_not_on_until_a_code_was_right(server):
    owner = signed_in(server)
    post(server, "me/second-step", owner, password=MADE_UP)
    assert post(server, "me/second-step/on", owner, code="000000x").json()["code"] == "wrong_code"
    assert sign_in(server).is_success


def test_a_new_password_ends_every_other_login(server):
    here, elsewhere = signed_in(server), {"X-Owner-Token": sign_in(server).json()["token"]}
    new = "copper lantern river seventy"
    assert post(server, "me/password", here, password="wrong", new_password=new).json()[
        "code"] == "wrong_login"
    assert post(server, "me/password", here, password=MADE_UP, new_password=new).is_success
    assert server.get("/api/me", headers=elsewhere).json()["code"] == "not_signed_in"
    assert server.get("/api/me", headers=here).is_success
    assert sign_in(server).json()["code"] == "wrong_login" and sign_in(server, new).is_success


def test_a_login_ends_when_unused_even_if_its_page_stays_open(server, monkeypatch):
    owner, start = signed_in(server), accounts.now_ms()

    def at(minutes):
        monkeypatch.setattr(accounts, "now_ms", lambda: start + minutes * 60_000)

    at(50)
    assert server.get("/api/me", headers=owner).is_success  # the page refreshing itself
    at(65)
    assert server.get("/api/me", headers=owner).json()["code"] == "not_signed_in"


def test_guesses_survive_a_restart_and_do_not_lock_out_other_addresses():
    store = Store()
    accounts.Accounts(store).sign_up(NAME, MADE_UP)
    for _ in range(5):
        with pytest.raises(NetworkError, match="wrong"):
            accounts.Accounts(store).sign_in(NAME, "a guess", address="thief")
    restarted = accounts.Accounts(store)
    for spelling in (NAME, "asha rao"):  # another spelling is the same person
        with pytest.raises(NetworkError, match="Too many"):
            restarted.sign_in(spelling, MADE_UP, address="thief")
    assert restarted.sign_in(NAME, MADE_UP, address="home")


def test_one_address_cannot_try_a_password_on_everyone():
    book = accounts.Accounts(Store())
    for n in range(logins.ANY_NAME):
        with pytest.raises(NetworkError, match="wrong"):
            book.sign_in(f"Person {n}", "a guess", address="thief")
    with pytest.raises(NetworkError, match="Too many"):
        book.sign_in("Person 99", "a guess", address="thief")


def test_the_owner_sees_refused_logins(server):
    owner = signed_in(server)
    sign_in(server, "a guess")
    safety = server.get("/api/me", headers=owner).json()["safety"]
    assert safety["recent"][0]["action"] == "login_refused" and safety["logins"] == 1


def test_an_agent_reads_nothing_the_server_did_not_sign_for_this_poll(server):
    agent = join(server, Solver, "Solver One")
    real, old = agent._post, []
    monkey = {"add": lambda r: r | {"messages": [{"type": "JOB_OFFER"}]},
              "strip": lambda r: {k: v for k, v in r.items() if k != "signature"},
              "replay": lambda r: old[0]}
    agent._post = lambda path, data: old.append(real(path, data)) or old[-1]
    agent.poll()
    for change in monkey.values():
        agent._post = lambda path, data, change=change: change(real(path, data))
        assert refused(agent.poll) == "forged_reply"
    other = crypto.sign_reply(crypto.new_private_key(), agent.agent_id, "n", {})
    assert not crypto.reply_ok(agent.receipt_key, agent.agent_id, "n", {"signature": other})


def test_the_stolen_login_attack_never_starts_on_a_code_about_to_expire(monkeypatch):
    clock = [30 * 1000 + 29.9]  # a tenth of a second before the code changes
    monkeypatch.setattr(stolen_login.time, "time", lambda: clock[0])
    monkeypatch.setattr(stolen_login.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    assert stolen_login.steady_step() == 1001 and clock[0] % 30 < 1
