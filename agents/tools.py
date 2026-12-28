"""Tools the built-in agents use around their AI. Plain code: exact, instant and free.

An AI is good at wording and poor at being sure. Each tool checks one thing it might get wrong and
returns a report, which the agent also shows to the operator.
"""
import re
from collections.abc import Iterable

from invigilator import checker
from invigilator.contracts import Skill, Step

# Which skills belong in which class. Made-up data, close to the usual Indian order
SYLLABUS = {6: {Skill.PERCENTAGES}, 7: set(Skill), 8: set(Skill), 9: set(Skill), 10: set(Skill)}
ADVANCED = re.compile(
    r"\b(?:differentiate|derivative|integral|integrate|sine|cosine|tangent|determinant|matrix|"
    r"probability|logarithm|log|complex roots|quadratic|vectors?|m/s)\b", re.IGNORECASE)
LONG_SENTENCE = 30  # words
SAME = 0.8  # share of words in common

_MONEY = re.compile(r"(?:₹|[Rr]s\.? ?)(\d+)|(\d+) rupees")


def report(name: str, checked: int, flagged: Iterable[str], fine: str) -> Step:
    found = list(flagged)
    return Step(kind="tool", name=name, checked=checked, flagged=len(found),
                detail=fine if not found else f"{len(found)} flagged", items=found[:12])


def simple_interest(text: str) -> str:
    """The sum for a direct simple interest question, or nothing unless its meaning is plain."""
    plain = text.replace(",", "")
    money = {a or b for a, b in _MONEY.findall(plain)}
    rate = set(re.findall(r"(\d+(?:\.\d+)?) ?(?:%|per ?cent)", plain))
    years = set(re.findall(r"(\d+) years?", plain))
    numbers = set(re.findall(r"\d+(?:\.\d+)?", plain))
    asks = re.split(r"(?<=[.?!]) ", plain.strip())[-1].lower()
    if ("interest" not in asks or re.search(r"\b(rate|amount|principal|sum)\b", asks)
            or "compound" in plain.lower() or not len(money) == len(rate) == len(years) == 1
            or numbers != money | rate | years):
        return ""
    return f"{money.pop()} * {rate.pop()} * {years.pop()} / 100"


# ---- setter ----

def calculator(questions: list) -> tuple[list, Step]:
    """Work out every formula and correct an answer key that does not follow from its own."""
    fixed, notes = [], []
    for number, q in enumerate(questions, start=1):
        try:
            value = checker.evaluate(q.formula)
        except ValueError as error:
            notes.append(f"Question {number}: {error}")
        else:
            right = checker.tidy(str(value))
            if not checker.same(q.answer, right) and checker.parses(right):
                notes.append(f"Question {number}: key {q.answer} corrected to {right}")
                q = q.model_copy(update={"answer": right})
        fixed.append(q)
    return fixed, report("Calculator", len(questions), notes, "Every key equals its formula")


def similarity_scan(texts: list[str]) -> Step:
    words = [set(re.findall(r"[a-z]+", text.lower())) for text in texts]
    alike = [f"Questions {i + 1} and {j + 1} are nearly the same"
             for i in range(len(words)) for j in range(i + 1, len(words))
             if len(words[i] & words[j]) >= SAME * len(words[i] | words[j])]
    return report("Similarity scan", len(texts), alike, "No near-duplicates")


def syllabus_lookup(topics: Iterable[str], school_class: int) -> Step:
    topics = sorted(set(topics))
    allowed = SYLLABUS.get(school_class, set())
    return report("Syllabus lookup", len(topics),
                  [f"{t} is not taught in Class {school_class}" for t in topics
                   if t not in allowed], f"All taught by Class {school_class}")


# ---- solver ----

def formula_library(texts: dict[str, str], answers: dict[str, str]) -> tuple[dict, Step]:
    """Solve direct simple interest questions with code, and prefer that to the AI's answer."""
    answers, notes, known = dict(answers), [], 0
    for qid, text in texts.items():
        if not (working := simple_interest(text)):
            continue
        known += 1
        right = checker.tidy(str(checker.evaluate(working)))
        if qid in answers and not checker.same(answers[qid], right):
            notes.append(f"{qid}: model gave {answers[qid]}, {working} = {right}")
            answers[qid] = right
    return answers, report("Formula library", known, notes,
                           "Agrees with the model" if known else "No matching formula")


def unit_check(texts: dict[str, str], answers: dict[str, str],
               confirmed: dict[str, str]) -> tuple[dict, Step]:
    """A count of people or things must be whole. Also compare units with what the setter said."""
    answers, notes = dict(answers), []
    for qid, text in texts.items():
        unit = checker.unit_of(text)
        if (said := confirmed.get(qid)) and said != unit:
            notes.append(f"{qid}: I read {unit}, the setter means {said}")
        if unit == "count" and qid in answers and checker.parses(answers[qid]) \
                and checker.parse_answer(answers[qid]).denominator != 1:
            notes.append(f"{qid}: {answers[qid]} is not a whole number, so I call it unclear")
            answers[qid] = "unclear"
    return answers, report("Unit check", len(texts), notes, "Units and whole numbers are right")


# ---- syllabus checker ----

def scope_scan(texts: dict[str, str]) -> tuple[set[str], Step]:
    """Questions that use mathematics from a higher class."""
    found = {qid: match[0] for qid, text in texts.items() if (match := ADVANCED.search(text))}
    return set(found), report("Scope scan", len(texts),
                              [f'{qid}: "{word}" is above this class'
                               for qid, word in found.items()], "Nothing above this class")


def readability(texts: dict[str, str]) -> Step:
    long = [qid for qid, text in texts.items()
            if max(len(s.split()) for s in re.split(r"(?<=[.?!]) ", text)) > LONG_SENTENCE]
    return report("Readability", len(texts), [f"{qid}: a sentence is over {LONG_SENTENCE} words"
                                              for qid in long], "Short, clear sentences")


def marks_guide(marks: dict[str, int], steps: dict[str, int]) -> Step:
    """Compare marks with the number of steps the setter reports. Advice only."""
    odd = [f"{qid}: {marks[qid]} marks for {n} step{'s' if n != 1 else ''}"
           for qid, n in steps.items() if qid in marks and marks[qid] > n + 1]
    return report("Marks guide", len(steps), odd, "Marks fit the working" if steps
                  else "The setter did not reply")


# ---- everyone ----

def compare_workings(questions: list[dict], turns: list) -> Step:
    """After a discussion turn: does each sum give what its stance says?"""
    other = {q["qid"]: q.get("other_working", "") for q in questions}
    odd = []
    for turn in turns:
        try:
            mine = checker.evaluate(turn.working)
            theirs = checker.evaluate(other.get(turn.qid) or turn.working)
        except ValueError:
            odd.append(f"{turn.qid}: a sum cannot be worked out")
            continue
        if turn.stance == "change" and mine != theirs:
            odd.append(f"{turn.qid}: agrees in words, but the sums differ")
    return report("Calculator", len(turns), odd, "Both sums worked out")




def read_histories(candidates: list[dict]) -> Step:
    """What the hiring agent took from each candidate's past jobs."""
    ranked = sorted(candidates, key=lambda c: -c["record"]["fit"])
    return Step(kind="tool", name="Work history review", checked=len(ranked),
                detail=f"Read {sum(c['record']['jobs'] for c in ranked)} past jobs",
                items=[f"{c['name']}: {c['record']['right']} of {c['record']['asked']} right,"
                       f" fit {c['record']['fit']}" for c in ranked])
