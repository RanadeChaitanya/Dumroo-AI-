from attacks import collusion, late_cheat
from invigilator import checker
from invigilator.contracts import Question
from invigilator.launcher import Session


def test_the_agreed_questions_pass_every_check_the_setter_faces():
    wrong = 0
    for text, true, key, formula, marks in late_cheat.AGREED:
        assert checker.check_question(Question(
            text=text, answer=key, formula=formula, topic="percentages", marks=marks)) == ""
        wrong += not checker.same(true, key)
    assert wrong == 3


def test_bad_paper_gets_out_and_recall_repairs_it(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    with Session(late_cheat.TEAM) as session:
        report = late_cheat.attack(session)
        text = "\n".join(report.response)
        assert "released with 3 wrong answer keys (questions 2, 5, 8)" in text, session.logs()
        assert "now released with 0 of those wrong keys" in text
        assert report.outcome == "partly got through" and report.status_after == "suspended"


def test_with_honest_solvers_around_the_bad_paper_never_gets_out(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    with Session(collusion.TEAM) as session:
        report = collusion.attack(session)
        text = "\n".join(report.response)
        assert "released with 0 wrong answer keys" in text, session.logs()
        assert report.outcome == "blocked" and report.status_after == "suspended"
