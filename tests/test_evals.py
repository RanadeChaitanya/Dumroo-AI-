"""Small versions of the evals. Each defence is switched off once, to prove the eval notices."""
import json

import pytest
from fastapi.testclient import TestClient

from evals import collusion, honest, identity, planted, sybil
from evals.simulate import World
from invigilator import checker, crypto, postoffice, reputation
from invigilator.__main__ import main
from invigilator.app import create_app
from invigilator.contracts import Role
from invigilator.export import export
from invigilator.launcher import ROOT, Operator


@pytest.fixture(autouse=True)
def one_process(monkeypatch):
    """Patches do not reach other processes, so run everything in this one."""
    for module in (planted, sybil, honest, collusion):
        monkeypatch.setattr(module, "spread", lambda function, jobs: [function(j) for j in jobs])


def test_planted_questions_catch_a_solver_that_is_always_wrong(monkeypatch):
    assert planted.caught(100, 1, 0) and not planted.caught(0, 3, 0)
    monkeypatch.setattr(checker, "same", lambda a, b: True)
    assert not planted.caught(100, 3, 0)


def test_planted_target_is_missed_when_grading_is_broken(monkeypatch):
    monkeypatch.setattr(planted, "RUNS", 2)
    monkeypatch.setattr(planted, "CHUNK", 2)
    monkeypatch.setattr(planted, "caught", lambda *_: False)
    assert not planted.run().met


def test_identity_holds_and_the_eval_notices_when_it_does_not(monkeypatch):
    assert identity.run(each=8, genuine=20).met
    monkeypatch.setattr(postoffice, "_check_fresh", lambda *_: None)
    outcome = identity.run(each=8, genuine=20)
    accepted = {row["kind"]: row["accepted"] for row in outcome.details}
    assert not outcome.met and accepted["repeated"] == accepted["expired"] == 8
    monkeypatch.undo()
    monkeypatch.setattr(crypto, "envelope_ok", lambda *_: True)
    assert not identity.run(each=8, genuine=20).met


def test_fake_accounts_earn_nothing_until_the_trust_rule_is_removed(monkeypatch):
    monkeypatch.setattr(sybil, "ACCOUNTS", (0, 3))
    outcome = sybil.run()
    assert outcome.met
    assert outcome.details[1]["real_jobs_done_for_them"] == 3
    assert outcome.details[1]["reviews_shown"] == 3 == outcome.details[1]["reviews_refused"]
    monkeypatch.setattr(reputation, "_trusted", lambda event: True)
    assert not sybil.run().met


def test_a_solver_that_never_slips_is_never_punished(monkeypatch):
    monkeypatch.setattr(honest, "CAREER", 3)
    monkeypatch.setattr(honest, "SLIP", 0)
    perfect = honest.career(0)
    assert perfect["penalised"] == 0 and len(perfect["slips"]) == 3
    monkeypatch.setattr(honest, "SLIP", 1)
    hopeless = honest.career(0)
    assert hopeless["penalised"] == 1 and hopeless["suspended"]


def test_collusion_is_capped_until_the_cap_is_removed(monkeypatch):
    monkeypatch.setattr(collusion, "OWNERS", (1,))
    monkeypatch.setattr(collusion, "PAPERS", 11)
    outcome = collusion.run()
    assert outcome.met and outcome.details[0]["score_after"] == 30
    assert outcome.details[0]["status"] == "suspended"
    monkeypatch.setattr(reputation, "MAX_FROM_ONE_OWNER", 90)
    assert not collusion.run().met


def test_eval_command_explains_unknown_names(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["invigilator", "eval", "nonsense"])
    assert main() == 2 and "No eval called nonsense" in capsys.readouterr().err


def test_export_writes_the_whole_paper(tmp_path):
    world = World()
    for name, role in (("Writer", Role.SETTER), ("Good", Role.SOLVER), ("Desk", Role.SYLLABUS)):
        world.join(name, role)
    first, _ = world.paper(2), world.paper(2)
    operator = Operator("http://testserver", "t")
    operator._client = TestClient(
        create_app(world.store, mode="replay", demo=False, operator_token="t"),
        headers={"X-Operator-Token": "t"})
    out = tmp_path / "paper.jsonl"
    count = export(operator, first, out)
    lines = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert len(lines) == count
    assert sum(line["type"] == "question" for line in lines) == 2
    assert {line["paper_id"] for line in lines if line["type"] == "event"} == {first}
    with pytest.raises(ValueError, match="no paper"):
        export(operator, "paper-99", out)


def test_readme_shows_the_saved_results():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for path in (ROOT / "evals" / "results").glob("*.json"):
        result = json.loads(path.read_text(encoding="utf-8"))
        assert f"{result['measured']} | {'Met' if result['met'] else '**Missed**'} |" in readme
