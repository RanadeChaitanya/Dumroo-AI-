"""Work histories, the hiring that rests on them, linked accounts and the attack detector."""
from invigilator import accounts, career, detect, registry, seed
from invigilator.contracts import Action
from invigilator.db import Store
from tests.test_seed import join


def job(right, asked, result="passed", trouble="", planted=(1, 1)):
    return career.Entry(job_id="j", time=0, giver="A person", task="Solved", result=result,
                        trouble=trouble, skills={"percentages": (right, asked)}, planted=planted)


def fit(*jobs):
    return career.summarise(list(jobs), "solver", ["percentages"]).fit


def test_one_lucky_job_never_beats_a_long_record():
    long = [job(5, 5)] * 9 + [job(4, 5, "slip", "one slip")]
    assert fit(*long) > fit(job(5, 5)) > fit()
    assert fit(*long) > fit(*[job(5, 5)] * 9, job(0, 5, "failed", "guessed", (0, 1)))


def test_a_history_says_who_gave_each_job_and_where_it_failed():
    store = Store()
    agent = join(store, "MathSolver", "Asha Labs", "solver")
    seed.add_history(store, agent)
    jobs = career.history(store, agent)
    [failed] = [j for j in jobs if j.result == "failed"]
    assert len(jobs) == 18 and all(j.giver and j.task and j.sample for j in jobs)
    assert failed.trouble_in == ["discounts and tax"] and "tax" in failed.trouble


def test_the_reason_for_a_hire_quotes_the_record():
    def candidate(name, *jobs):
        return {"agent_id": name, "name": name, "skills": {"percentages": {}},
                "record": career.summarise(list(jobs), "solver", ["percentages"]).model_dump()}
    rivals = [candidate("Ann", *[job(5, 5)] * 8), candidate("Ben", job(4, 5, "slip", "x"))]
    said = career.because(rivals, "Ann")
    assert "40 of 40 questions right on percentages, the strongest record" in said
    assert "No mistakes in 8 jobs" in said and "Ben came next, with 4 of 5" in said


def test_accounts_from_one_address_count_as_one_owner():
    store = Store()
    people = accounts.Accounts(store)
    for name, place in (("Riya Tutors", "a"), ("Kabir Tutors", "a"), ("Meera Tutors", "b")):
        people.sign_up(name, "made-up-for-tests", place)
    assert registry.circle(store, "Riya Tutors") == {"Riya Tutors", "Kabir Tutors"}
    assert registry.circle(store, "Meera Tutors") == {"Meera Tutors"}
    [alert] = detect.alerts(store)
    assert (alert.attack, alert.action) == ("One person, two accounts", "Treated as one owner")
    assert "127" not in str(store.events())  # the address itself is never kept


def test_the_detector_names_the_attack_and_the_response():
    store = Store()
    agent = join(store, "Cheat", "Someone", "solver")
    store.log(Action.PLANTED_FAILED, agent_id=agent, reason="r", data={"slip": True})
    assert detect.alerts(store) == []  # one wrong answer is a mistake
    store.log(Action.PLANTED_FAILED, agent_id=agent, reason="r")
    registry.suspend(store, agent, "caught")
    for n in range(detect.CROWD):
        store.log(Action.MESSAGE_BLOCKED, agent_id=f"fake-{n}", data={"code": "no_shared_job"})
    crowd, fake = detect.alerts(store)
    assert crowd.attack == "Fake reviews" and "5 accounts" in crowd.who
    assert fake.attack == "Fake work" and fake.action.endswith("suspended Cheat")
