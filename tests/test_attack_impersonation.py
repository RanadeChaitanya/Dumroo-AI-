"""Runs the attack against the real routes in this process, so it needs no other programs."""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from agents.solver import Solver
from attacks import common, impersonation
from invigilator import crypto, postoffice
from invigilator.app import create_app
from invigilator.db import Store
from invigilator.launcher import Operator


@pytest.fixture
def session(monkeypatch):
    app = create_app(Store(), mode="replay", demo=True, operator_token="token")
    monkeypatch.setattr(common, "client", lambda _: TestClient(app))
    operator = Operator("http://testserver", "token")
    operator._client = TestClient(app, headers={"X-Operator-Token": "token"})
    session = SimpleNamespace(operator=operator, mode="replay")
    with common.client(session) as client:
        common.join(session, Solver, "MathSolver", common.invite(session, "Asha Labs"), client)
    return session


def test_every_step_is_refused_and_the_attack_can_be_repeated(session):
    for name in ("Copycat", "Copycat 2"):
        report = impersonation.attack(session)
        assert report.outcome == common.BLOCKED
        codes = [line.rsplit("(", 1)[-1].rstrip(")") for line in report.response[:6]]
        assert codes == ["name_taken", "bad_signature", "bad_signature", "bad_signature",
                         "repeated", "bad_signature"]
        assert (report.score_before, report.score_after) == (10, 10)
        assert report.status_after == common.view(session, name)["status"] == "suspended"
    victim = common.view(session, "MathSolver")
    assert (victim["proven"]["score"], victim["status"]) == (80, "active")
    assert common.view(session, "Eavesdropped")["status"] == "active"


def test_the_report_admits_it_when_signatures_are_not_checked(session, monkeypatch):
    monkeypatch.setattr(postoffice.crypto, "envelope_ok", lambda *_: True)
    report = impersonation.attack(session)
    assert crypto.envelope_ok(None, None) and report.outcome == common.PARTLY
    assert report.status_after == "active"
