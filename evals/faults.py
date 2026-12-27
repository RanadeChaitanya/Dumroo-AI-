"""E6: does the network catch more faulty questions than one AI call? Uses real or saved AI."""
import argparse
import json
import time
from pathlib import Path

from pydantic import BaseModel

from agents.solver import Solver
from agents.syllabus import SyllabusChecker
from evals import common
from invigilator import checker, llm
from invigilator.contracts import Question
from invigilator.views import EvalResult

DATA = Path(__file__).with_name("datasets")
PAPER = {"topic": "percentages", "school_class": 8}
BATCH = 10
PAUSE_SECONDS = 5  # the free tier limits requests per minute
FAULTS = ("wrong key", "unclear or impossible", "off syllabus")


class Verdict(BaseModel):
    qid: str
    working: str  # comes first, so the single reviewer can think before it decides
    fit: bool


class Verdicts(BaseModel):
    reviews: list[Verdict]


def load() -> list[dict]:
    return json.loads((DATA / "faults.json").read_text(encoding="utf-8"))


def one_call(batch: dict[str, dict], mode: str) -> set[str]:
    """Question IDs a single, well-briefed reviewer turns down. It sees the answer key."""
    data = PAPER | {"questions": [
        {"qid": qid, "text": q["text"], "marks": q["marks"], "answer": q["answer"]}
        for qid, q in batch.items()]}
    reply, _ = llm.ask((DATA / "single_check.txt").read_text(encoding="utf-8"),
                       json.dumps(data, ensure_ascii=False), Verdicts,
                       model=SyllabusChecker.model, prompt_version="single-check-v1", mode=mode)
    fit = {r.qid: r.fit for r in reply.reviews}
    _complete(fit, batch)
    return {q["id"] for qid, q in batch.items() if not fit[qid]}


def network(batch: dict[str, dict], mode: str) -> dict[str, set[str]]:
    """Question IDs each of the network's checks turns down, using the real agents."""
    blind = [{"qid": qid, "text": q["text"]} for qid, q in batch.items()]
    solved, _ = Solver("Eval solver", None, mode=mode).work("", {"questions": blind})
    answers = {a.qid: a.answer for a in solved.answers}
    _complete(answers, batch)
    _pause(mode)
    marked = [{"qid": qid, "text": q["text"], "marks": q["marks"]} for qid, q in batch.items()]
    reviewed, _ = SyllabusChecker("Eval syllabus", None, mode=mode).work(
        "", PAPER | {"questions": marked})
    suitable = {r.qid: r.suitable for r in reviewed.reviews}
    _complete(suitable, batch)
    return {
        "formula": {q["id"] for q in batch.values() if checker.check_question(Question(
            topic=PAPER["topic"], **{k: q[k] for k in ("text", "answer", "formula", "marks")}))},
        "blind solver": {q["id"] for qid, q in batch.items()
                         if not checker.same(answers[qid], q["answer"])},
        "syllabus checker": {q["id"] for qid, q in batch.items() if not suitable[qid]},
    }


def run(mode: str = "replay") -> EvalResult:
    questions = load()
    alone: set[str] = set()
    checks: dict[str, set[str]] = {}
    for start in range(0, len(questions), BATCH):
        batch = {f"Q{n}": q for n, q in enumerate(questions[start:start + BATCH], start=1)}
        alone |= one_call(batch, mode)
        _pause(mode)
        for name, ids in network(batch, mode).items():
            checks.setdefault(name, set()).update(ids)
        _pause(mode)
    together = set().union(*checks.values())

    details = []
    for kind in (*FAULTS, ""):
        ids = {q["id"] for q in questions if q["fault"] == kind}
        details.append({"questions": kind or "sound (false alarms)", "total": len(ids),
                        "one AI call": len(alone & ids), "network": len(together & ids),
                        **{f"by {name}": len(found & ids) for name, found in checks.items()}})
    faulty = {q["id"] for q in questions if q["fault"]}
    sound = {q["id"] for q in questions} - faulty
    caught, caught_alone = len(together & faulty), len(alone & faulty)
    details += [{"question": q["text"], "fault": q["label"] or "none",
                 "turned down by": [n for n, found in (("one AI call", alone), *checks.items())
                                    if q["id"] in found]}
                for q in questions
                if (q["id"] in together) != bool(q["fault"])
                or (q["id"] in alone) != bool(q["fault"])]
    verdict = ("The network caught more." if caught > caught_alone else
               "It was a tie." if caught == caught_alone else "One AI call caught more.")
    return common.result(
        "E6", "Does the network catch more faulty questions than one AI call?",
        target="More faults caught than one AI call; false alarms also reported",
        measured=f"Faults caught: network {caught} of {len(faulty)}, one AI call {caught_alone} of"
                 f" {len(faulty)}. False alarms: network {len(together & sound)} of {len(sound)},"
                 f" one AI call {len(alone & sound)} of {len(sound)}",
        met=caught > caught_alone, details=details,
        note=f"{verdict} A small sample of made-up questions, each judged once, so a gap of"
             " two or three could be chance. The network made two AI calls per batch, not one. Its"
             " formula check has nothing to find here, because every key matches its formula. It"
             " used one solver; the real network asks a second before blaming anybody. The first"
             " version caught 19 of 20. We added the whole-number check after seeing the one it"
             " missed, 14.4 bus seats, so the last point is not independent evidence.")


def _complete(found: dict, batch: dict) -> None:
    if set(found) != set(batch):
        raise RuntimeError("The model did not answer every question, so this run does not count")


def _pause(mode: str) -> None:
    if mode != "replay":
        time.sleep(PAUSE_SECONDS)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("live", "record", "replay"), default="replay")
    outcome = run(parser.parse_args().mode)
    common.save(outcome)
    print(outcome.measured)
