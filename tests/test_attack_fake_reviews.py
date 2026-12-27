from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from attacks import common, fake_reviews
from invigilator import reputation
from invigilator.app import create_app
from invigilator.db import Store
from invigilator.jobs import Network
from invigilator.launcher import Operator


@pytest.fixture
def session(monkeypatch):
    """The real server, in this process."""
    app = create_app(Store(), mode="replay", demo=True, operator_token="t")
    operator = Operator("http://testserver", "t")
    operator._client = TestClient(app, headers={"X-Operator-Token": "t"})
    monkeypatch.setattr(common, "client", lambda _: TestClient(app))
    return SimpleNamespace(operator=operator, mode="replay", url="http://testserver")


def test_fake_reviews_are_refused_and_earn_nothing(session):
    for _ in range(2):
        report = fake_reviews.attack(session)
        assert report.outcome == common.BLOCKED
        assert (report.score_before, report.score_after) == (10, 10)
        text = "\n".join(report.response)
        assert "40 extra accounts joined" in text and "40 of their 40 reviews were refused" in text
        assert "5.0 out of 5" in text and "still cannot" in text


def test_report_admits_it_if_reviews_ever_earn_points(session, monkeypatch):
    monkeypatch.setattr(reputation, "_history", lambda events, owner: [
        SimpleNamespace(change=5, score=10 + sum(e.action == "review_received" for e in events))])
    monkeypatch.setattr(Network, "_check_review", lambda *_: None)
    report = fake_reviews.attack(session)
    assert report.outcome == common.THROUGH and "defence failed" in report.explanation
    assert report.score_after == 52
