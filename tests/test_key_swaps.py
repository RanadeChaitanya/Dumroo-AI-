"""Agents swap their signing keys every few minutes, so a stolen copy soon expires."""
import httpx
import pytest
from test_attack_impersonation import session  # noqa: F401  (a fixture)

from agents.base import Refused
from agents.solver import Solver
from attacks import common
from attacks.stolen_key import copied


@pytest.fixture
def agent(session):  # noqa: F811
    with common.client(session) as client:
        yield common.join(session, Solver, "Roller", common.invite(session, "Roller Ltd"), client)


def swap(agent):
    old, agent.key_until = agent._key, 0
    agent.poll()
    assert agent._key != old


def refused(program):
    with pytest.raises(Refused) as error:
        program.poll()
    return error.value.code


def test_a_copy_stops_working_after_the_next_swap_and_the_agent_carries_on(agent):
    agent.poll()
    thief = copied(agent)
    swap(agent)
    assert refused(thief) == "old_key"
    agent.poll()


def test_a_lost_reply_does_not_lock_the_agent_out(agent):
    send, old = agent._post, agent._key

    def lose_the_reply(path, data):
        send(path, data)
        raise httpx.ReadTimeout("lost")

    agent.key_until, agent._post = 0, lose_the_reply
    with pytest.raises(httpx.TransportError):
        agent.poll()
    agent._post = send
    agent.poll()
    assert agent._key != old


def test_a_thief_who_swaps_the_key_is_shut_out_when_the_agent_returns(agent, monkeypatch):
    agent.poll()
    thief = copied(agent)
    monkeypatch.setattr("invigilator.postoffice.QUIET_MS", -1)  # the agent was closed for a while
    swap(thief)
    assert refused(agent) == "key_in_two_places"
    assert refused(thief) == "agent_blocked"


def test_a_new_key_needs_proof(agent, monkeypatch):
    agent.key_until = 0
    monkeypatch.setattr("agents.base.crypto.next_key",
                        lambda key, me: {"new_key": "x" * 44, "proof": "none"})
    assert refused(agent) == "bad_key"
