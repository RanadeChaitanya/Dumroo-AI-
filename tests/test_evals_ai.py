from collections import Counter
from fractions import Fraction as F

import pytest

from evals import faults, hiring
from invigilator import checker, llm
from invigilator.contracts import Question

# Worked out again from the wording, by a different route from the formula in the data.
SOUND = {
    1: F(1500) / F(3, 4), 2: 960 - 960 // 5, 3: F(160, 640) * 100, 4: 100 - F(10000, 12500) * 100,
    5: 4000 - 400 - 180, 6: 100 - F(15, 60) * 100, 7: F(1120) / F(28, 25), 8: 800 + 800 + 64,
    9: 24 * 3.5, 10: 420 * 3, 11: 90 * F(5, 2), 12: 4500 - 540, 13: 650 * F(6, 25),
    14: 18000 - 11700, 15: 4200 - 3300, 16: F(7, 20) * 100, 17: 850 * 4, 18: F(3, 25) * 100,
    19: F(160) / F(2, 5), 20: 500 - 360}
WRONG_KEY = {1: 1200, 2: 495, 3: 25, 4: 20, 5: 1440, 6: 72, 7: 500, 8: 1050}


@pytest.fixture(autouse=True)
def no_key(monkeypatch, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setattr(llm, "ENV_FILE", tmp_path / "none")


def test_dataset_is_what_it_says():
    rows = {q["id"]: q for q in faults.load()}
    assert Counter(q["fault"] for q in rows.values()) == {
        "": 20, "wrong key": 8, "unclear or impossible": 6, "off syllabus": 6}
    for n, right in SOUND.items():
        assert checker.parse_answer(rows[f"sound-{n}"]["answer"]) == right
    for n, right in WRONG_KEY.items():
        assert checker.parse_answer(rows[f"wrong-{n}"]["answer"]) != right
        assert str(right) in rows[f"wrong-{n}"]["label"]
    # All but one fault gets past the checks in code, so the AI checks have to find it
    caught = []
    for q in rows.values():
        fields = {k: q[k] for k in ("text", "answer", "formula", "marks")}
        if checker.check_question(Question(topic="percentages", **fields)):
            caught.append(q["text"])
        assert bool(q["fault"]) == bool(q["label"])
    assert len(caught) == 1 and "48" in caught[0]  # 30% of 48 bus seats


def test_saved_replies_reproduce_the_published_results():
    for module in (faults, hiring):
        outcome = module.run()
        path = faults.common.RESULTS / f"{outcome.id}.json"
        published = type(outcome).model_validate_json(path.read_text(encoding="utf-8"))
        assert (outcome.measured, outcome.met, outcome.details) == (
            published.measured, published.met, published.details)


def test_a_changed_prompt_is_never_answered_from_old_replies(monkeypatch, tmp_path):
    prompt = (faults.DATA / "single_check.txt").read_text(encoding="utf-8")
    (tmp_path / "single_check.txt").write_text(prompt + "Be strict.", encoding="utf-8")
    questions = faults.load()
    monkeypatch.setattr(faults, "DATA", tmp_path)
    with pytest.raises(llm.LlmError, match="No saved reply"):
        faults.one_call({f"Q{n}": q for n, q in enumerate(questions[:10], 1)}, "replay")


def test_a_failed_ai_call_is_not_counted_as_a_good_hire(monkeypatch, tmp_path):
    monkeypatch.setattr(llm, "FIXTURES", tmp_path)
    with pytest.raises(RuntimeError, match="No saved reply"):
        hiring.pick(("best", "middle", "weak"), hiring.CLEAR, "replay")
