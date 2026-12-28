"""Save AI replies for the example paper's questions and the planted ones it can be given.

Replay joins saved replies question by question, so with these any order of work has an answer.
Run from the root, with a key in .env: python -m scripts.record_known
"""
import json
import random

from agents.base import PROMPT_VERSION, PROMPTS
from agents.more import CrossSolver, SecondSyllabusChecker
from agents.solver import Solver
from agents.syllabus import SyllabusChecker
from invigilator import checker, llm
from invigilator.attack_runner import EXAMPLE
from invigilator.contracts import Role, Skill, SolverResult, SyllabusResult

ATTEMPTS, BATCH = 8, 12
WANTED = [Skill(s) for s in EXAMPLE["skills"]]


def written() -> list[dict]:
    """The questions the setter wrote for the example and for the default paper."""
    found = []
    for path in sorted(llm.FIXTURES.glob("*.json")):
        saved = json.loads(path.read_text(encoding="utf-8"))
        if saved["prompt_version"].startswith("setter") and saved["model"] != Solver.model:
            asked = json.loads(saved["user"])
            if asked.get("notes", "") in ("", EXAMPLE["notes"]):
                found += [q | {"school_class": asked["school_class"]}
                          for q in json.loads(saved["reply"])["questions"]]
    return found


def planted(role: Role) -> list[str]:
    """What `Network.mix` can plant with a fixed seed, in the first few tries at a job."""
    texts = set()
    for attempt in range(ATTEMPTS):
        for part in ([], *([skill] for skill in WANTED)):
            def rng(part=part, attempt=attempt):
                return random.Random(f"invigilator:batch:{role}:{attempt}" + ":".join(["", *part]))
            if role == Role.SYLLABUS:
                texts.add(checker.planted_syllabus(rng()))
                continue
            for count in (1, 2):
                for skills in (part or WANTED, part or list(Skill)):
                    texts |= {text for text, *_ in checker.planted_solver(rng(), count, skills)}
    return sorted(texts)


def save(agent, prompt: str, schema, rest: dict, questions: list[dict]) -> None:
    system = (PROMPTS / f"{prompt}.txt").read_text(encoding="utf-8")
    for start in range(0, len(questions), BATCH):
        batch = [{"qid": f"Q{n}", **q} for n, q in enumerate(questions[start:start + BATCH], 1)]
        llm.ask(system, json.dumps({**rest, "questions": batch}, ensure_ascii=False), schema,
                model=agent.model, prompt_version=f"{prompt}-{PROMPT_VERSION}", mode="record")
        print(f"{agent.__name__}: {len(batch)} questions")


def main() -> None:
    ours = written()
    texts = sorted({q["text"] for q in ours} | set(planted(Role.SOLVER)))
    for solver in (Solver, CrossSolver):
        save(solver, "solver", SolverResult, {}, [{"text": text} for text in texts])
    off = [{"text": text, "marks": 2} for text in planted(Role.SYLLABUS)]
    for checker_ in (SyllabusChecker, SecondSyllabusChecker):
        for topic, school_class in ((", ".join(WANTED), EXAMPLE["school_class"]),
                                    ("percentages", 8)):
            real = [{"text": q["text"], "marks": q["marks"]} for q in ours
                    if q["school_class"] == school_class]
            save(checker_, "syllabus", SyllabusResult,
                 {"topic": topic, "school_class": school_class}, real + off)


if __name__ == "__main__":
    main()
