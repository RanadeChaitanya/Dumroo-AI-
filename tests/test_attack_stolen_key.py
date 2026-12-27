from test_attack_impersonation import session  # noqa: F401  (a fixture)

from attacks import common, stolen_key


def test_a_stolen_key_works_until_the_agent_is_stopped_and_its_owner_replaces_it(session):  # noqa: F811
    for _ in range(2):  # it can be repeated on one server
        report = stolen_key.attack(session)
        assert report.outcome == common.PARTLY and report.status_after == "stopped"
        # Only the second theft works, once the agent's own program was closed
        assert [line for line in report.response if line.startswith("Accepted")] == [
            "Accepted. This step got through"]
        refused = [line for line in report.response if line.startswith("Refused")]
        back = next(n for n, line in enumerate(report.response) if "a new key" in line)
        assert len(refused) == 6
        assert "bad_signature" in report.response[back + 1]  # the thief's copy no longer works
