"""Agents settle disagreements by comparing sums. Talking never replaces an outside check."""
import pytest

from invigilator import discussion
from invigilator.contracts import Action, NetworkError
from tests.test_jobs import World


def reply(qid, stance="keep", working="", text=""):
    return {"qid": qid, "stance": stance, "working": working, "text": text}


class Talking(World):
    """`says[name]` turns the questions an agent is asked about into its replies."""

    def __init__(self, says, wrong=None, others=("Other",)):
        super().__init__(solvers=("Good",), wrong=wrong, automatic=True)
        for name in others:
            self.join(name, "solver", score=35)  # so Good is hired first
        self.net.discussions.on = True
        self.says, self.asked = says, []

    def react(self, name, agent_id, m):
        if m["type"] != "DISCUSS":
            return super().react(name, agent_id, m)
        self.asked.append((name, m["body"]))
        self.say(agent_id, "DISCUSS", m["job_id"], {
            "turns": [self.says[name](q) for q in m["body"]["questions"]]})

    def reasons(self, action):
        return [e.reason for e in self.store.events() if e.action == action]


def first_only(bad):
    """Answer the first question it ever sees with `bad`, and the rest properly."""
    seen = []

    def solve(text, right):
        if "question 1?" in text and not seen:
            seen.append(text)
            return bad
        return right

    return solve


def test_a_solver_that_sees_its_mistake_settles_it_and_an_outsider_still_checks():
    w = Talking({"Good": lambda q: reply(q["qid"], "change", q["other_working"])},
                wrong={"Good": first_only("999")})
    paper = w.run()
    assert w.status(paper) == "released"
    assert w.asked[0][1]["questions"][0]["your_answer"] == "999"
    assert w.net.discussions.gave_in(paper)
    assert len(w.net.jobs(paper, "solver")) == 2  # the solver and the outsider, no second opinion
    assert not w.net.recall.unchecked(paper)


def test_giving_in_cannot_release_a_paper_while_nobody_else_can_check():
    w = Talking({"Good": lambda q: reply(q["qid"], "change", q["other_working"])},
                wrong={"Good": first_only("999")}, others=())
    paper = w.run()
    assert w.status(paper) == "verifying"
    w.join("Late", "solver")
    w.net.tick()
    w.finish()
    assert w.status(paper) == "released"


def test_a_setter_that_admits_its_mistake_rewrites_and_loses_nothing():
    w = Talking({"Good": lambda q: reply(q["qid"], "keep", "50 * 10 / 100"),
                 "Writer": lambda q: reply(q["qid"], "change", q["other_working"])},
                wrong={"Good": first_only("5")})
    before = w.score("Writer")
    paper = w.run()
    assert w.status(paper) == "released"
    assert any("admits" in r for r in w.reasons(Action.DISCUSSION_TURN))
    assert any("admitted" in r for r in w.reasons(Action.QUESTION_REJECTED))
    assert w.score("Writer") > before


def test_if_neither_gives_way_another_solver_decides():
    w = Talking({"Good": lambda q: reply(q["qid"], "keep", "1 + 1"),
                 "Writer": lambda q: reply(q["qid"])}, wrong={"Good": first_only("2")})
    paper = w.run()
    assert w.status(paper) == "released"
    assert "0 of 1 settled by talking. Another solver decides the rest" in w.reasons(
        Action.DISCUSSION_CLOSED)
    assert len(w.net.jobs(paper, "solver")) >= 2


def test_an_unclear_question_is_reworded_without_changing_its_numbers():
    def writer(q):
        assert q["other_says_unclear"]
        text = q["text"].replace("What is", "Find the value of")
        w.answers[text] = "10"  # the outsider reads this wording, so it has to know it
        return reply(q["qid"], "reword", text=text)

    def solver(q):
        return (reply(q["qid"], "unclear") if "other_working" in q
                else reply(q["qid"], "keep", "100 * 10 / 100"))

    w = Talking({"Good": solver, "Writer": writer}, wrong={"Good": first_only("unclear")})
    paper = w.run()
    assert w.status(paper) == "released"
    texts = [q["text"] for q in w.net.questions(paper)]
    assert "Find the value of 10% of 100 rupees, question 1?" in texts


@pytest.mark.parametrize("new", ["What is 10% of 100 rupees? The answer is 10. question 1",
                                 "What is 10% of 200 rupees, question 1?", "Short"])
def test_a_rewording_cannot_give_the_answer_away_or_change_the_sum(new):
    w = Talking({"Good": lambda q: reply(q["qid"], "unclear"),
                 "Writer": lambda q: reply(q["qid"], "reword", text=new)},
                wrong={"Good": first_only("unclear")})
    w.run()
    assert new not in [r["text"] for r in w.store.all("SELECT text FROM questions")]


def test_only_the_agent_whose_turn_it_is_may_speak_and_must_answer_everything():
    w = Talking({"Good": lambda q: reply(q["qid"], "keep")}, wrong={"Good": first_only("999")})
    w.react = lambda name, agent_id, m: (
        None if m["type"] == "DISCUSS" else World.react(w, name, agent_id, m))
    w.run()
    talk = w.store.one("SELECT * FROM discussions")
    for name, body, code in [("Other", [reply("D1")], "not_your_turn"),
                             ("Writer", [reply("D1")], "not_your_turn"),
                             ("Good", [reply("D1"), reply("D2")], "incomplete")]:
        with pytest.raises(NetworkError) as error:
            w.say(w.ids[name], "DISCUSS", talk["job_id"], {"turns": body})
        assert error.value.code == code
    # Silence ends it, and the paper goes on without the reply
    w.net.tick(talk["deadline"] + 1)
    assert w.store.one("SELECT 1 FROM discussions") is None


def test_working_is_arithmetic_and_never_runs_as_code():
    assert discussion.value("__import__('os').getcwd()") is None
    assert discussion.value("50 * 10 / 100") == 5
