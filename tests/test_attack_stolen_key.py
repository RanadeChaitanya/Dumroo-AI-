from test_attack_impersonation import session  # noqa: F401  (a fixture)

from attacks import common, stolen_key


def test_a_stolen_key_works_only_until_the_agent_is_stopped(session):  # noqa: F811
    for _ in range(2):  # it can be repeated on one server
        report = stolen_key.attack(session)
        assert report.outcome == common.PARTLY and report.status_after == "stopped"
        assert [line for line in report.response if line.startswith("Accepted")] == [
            "Accepted. This step got through"]
        assert len([line for line in report.response if line.startswith("Refused")]) == 3
