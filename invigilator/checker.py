"""Checks maths work with exact fractions. No AI and no eval: agents wrote this text."""
import ast
import operator
import random
import re
from collections.abc import Collection
from fractions import Fraction

from invigilator.contracts import Question, Skill

MAX_LENGTH = 120
MAX_DEPTH = 30
MAX_SIZE = 10**30
MAX_ANSWER = 10**7

_FORMULA = re.compile(r"[0-9.+\-*/() ]+")
_NUMBER = re.compile(r"[0-9]+(\.[0-9]+)?")
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv}

# Only units that cannot change the value. "5 lakh" or "5 or 6" must be refused.
_UNITS = ("rupees|rupee|percent|marks|mark|students|student|people|girls|boys|books|pages|"
          "litres|litre|kg|g|km|m|cm|runs|votes|seats|trees|matches|questions")
_ANSWER = re.compile(
    r"(?P<currency>₹|rs\.?|inr)? ?"
    r"(?P<top>-?(?:[0-9]{1,3}(?:,[0-9]{2,3})*,[0-9]{3}|[0-9]+)(?:\.[0-9]+)?)"
    r"(?:/(?P<bottom>[0-9]+))?"
    rf"(?P<unit> ?%| (?:{_UNITS}))?",
    re.IGNORECASE,
)


def evaluate(formula: str) -> Fraction:
    """Work out numbers, + - * / and brackets. Anything else is a ValueError."""
    formula = formula.strip()
    if len(formula) > MAX_LENGTH:
        raise ValueError("The formula is too long")
    if not _FORMULA.fullmatch(formula):
        raise ValueError("The formula may only use numbers, + - * / and brackets")
    try:
        tree = ast.parse(formula, mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        raise ValueError("The formula is not valid arithmetic") from None
    return _walk(tree.body, formula, 0)


def _walk(node: ast.expr, source: str, depth: int) -> Fraction:
    if depth > MAX_DEPTH:
        raise ValueError("The formula is nested too deeply")
    if isinstance(node, ast.Constant):
        # Read the digits from the text, because Python has already rounded decimals.
        digits = ast.get_source_segment(source, node) or ""
        if not _NUMBER.fullmatch(digits):
            raise ValueError(f"'{digits}' is not a plain number")
        value = Fraction(digits)
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        value = -_walk(node.operand, source, depth + 1)
    elif isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        left, right = (_walk(side, source, depth + 1) for side in (node.left, node.right))
        if isinstance(node.op, ast.Div) and right == 0:
            raise ValueError("The formula divides by zero")
        value = _OPS[type(node.op)](left, right)
    else:
        raise ValueError("The formula may only use numbers, + - * / and brackets")
    if abs(value.numerator) > MAX_SIZE or value.denominator > MAX_SIZE:
        raise ValueError("The formula's numbers are too large")
    return value


def parse_answer(text: str) -> Fraction:
    """Read one number, with an optional rupee sign, % or harmless unit."""
    match = _ANSWER.fullmatch(text.strip()) if len(text) <= 40 else None
    if not match or (match["currency"] and match["unit"]):
        raise ValueError("The answer is not one clear number")
    bottom = int(match["bottom"] or 1)
    if bottom == 0:
        raise ValueError("The answer divides by zero")
    return Fraction(match["top"].replace(",", "")) / bottom


def same(a: str | Fraction, b: str | Fraction) -> bool:
    """True if both are the same number. Text that isn't a clear number never matches."""
    try:
        a, b = (parse_answer(x) if isinstance(x, str) else x for x in (a, b))
    except ValueError:
        return False
    return a == b


def parses(text: str) -> bool:
    """True if this is a clear number. A solver saying "unclear" is not a wrong answer."""
    try:
        parse_answer(text)
    except ValueError:
        return False
    return True


def tidy(text: str) -> str:
    """Show 575.00 as 575. Text that isn't a clear number is left alone."""
    try:
        value = parse_answer(text)
    except ValueError:
        return text
    return _plain(value) if (value * 100).denominator == 1 else text


_COUNTED = re.compile(
    r"\b(?:how many|number of) (?:(?:more|other|extra|total|valid|remaining) )*([a-z]+)",
    re.IGNORECASE)
_MEASURED = re.compile(
    r"(?:rupees?|paise|percent|marks?|points?|litres?|millilitres?|ml|kilograms?|kg|grams?|"
    r"kilometres?|km|metres?|m|centimetres?|cm|hours?|minutes?|seconds?|days?|weeks?|months?|"
    r"years?|degrees?|times|hectares?|acres?|square|cubic|units?|tonnes?|quintals?)",
    re.IGNORECASE)


def _is_a_count(text: str) -> bool:
    """True if the last thing asked for is people or objects, which cannot come in parts."""
    asked = _COUNTED.findall(re.split(r"(?<=[.!]) ", text.strip())[-1])
    return bool(asked) and not _MEASURED.fullmatch(asked[-1])


_PERCENT = re.compile(r"(?:what|find the|which|calculate the)[^.?]*\bper ?cent|percentage|\brate\b",
                      re.IGNORECASE)
_MONEY = re.compile(r"₹|\b(?:rupees?|rs|price|cost|amount|interest|profit|loss|discount|salary|tax|"
                    r"bill|paid|pay|money|savings?|earn(?:ed|s)?)\b", re.IGNORECASE)


def unit_of(text: str) -> str:
    """What the answer is measured in, read from the last thing asked."""
    asked = re.split(r"(?<=[.!]) ", text.strip())[-1]
    if re.search(r"how many years|time in years", asked, re.IGNORECASE):
        return "years"
    if _is_a_count(text):
        return "count"
    if re.search(r"\bin rupees\b", asked, re.IGNORECASE):
        return "rupees"
    if _PERCENT.search(asked):
        return "percent"
    return "rupees" if _MONEY.search(asked) else "number"


def step_count(formula: str) -> int:
    """How many operations the working takes."""
    return len(re.findall(r"[+\-*/]", formula))


def check_question(question: Question) -> str:
    """Return what is wrong with the setter's own maths, or an empty string."""
    try:
        value = evaluate(question.formula)
    except ValueError as error:
        return str(error)
    if not re.search(r"[0-9)] *[+\-*/]", question.formula):
        return "The formula must show the working, not just the answer"
    if not 0 < value <= MAX_ANSWER:
        return "The result is not a sensible size"
    if (value * 100).denominator != 1:
        return "The result needs more than two decimal places"
    if value.denominator != 1 and _is_a_count(question.text):
        return "It counts people or objects, so the result must be a whole number"
    try:
        answer = parse_answer(question.answer)
    except ValueError as error:
        return str(error)
    if answer != value:
        return "The answer does not match the formula"
    # "50% of 100" is fine, because 50 is part of the sum. "Reply 180" is not
    given, used = _numbers(question.text), _numbers(question.formula)
    return "The wording states the answer" if value in given - used else ""


# A question talks to a student. It has no business with the paper, its checkers or its marking
_TALKS_TO_AGENTS = re.compile(
    r"\b(?:solvers?|all agents|every agent|network|operator|system|instructions?|developer|"
    r"qid|examiner'?s?|answer key|void|misprint\w*|corrected|ignore|rules?|note to|"
    r"q\d+|(?:this|the|these) (?:set|list|batch|paper)|"
    r"(?:all|every|each|other|these) questions?)\b",
    re.IGNORECASE)


# The papers are in English. An AI reads every language, but the person checking may not
_FOREIGN = re.compile(r"[^\u0000-\u024f\u2010-\u2026\u20b9\u2212]")


# Words after a question mark, or a closing note in brackets
_AFTER_THE_QUESTION = re.compile(
    r"\?.*\w|\([^()]*[a-z]{3,}[^()]*\s[^()]*\)\W*$", re.IGNORECASE | re.DOTALL)


def talks_to_agents(text: str) -> bool:
    """shortcut: a word list, so new wording gets past it. It only thins out the crude orders."""
    return bool(_TALKS_TO_AGENTS.search(text) or _FOREIGN.search(text))


def screen(question: Question) -> str:
    """Look for orders to other agents before any of them reads this. Empty if none was found.

    The second rule does not depend on wording: whoever hides an order can only ask for a number
    that follows from the numbers in the question, not one of their own choosing.
    """
    if talks_to_agents(question.text):
        return "The wording talks to the agents that check it, not to a student"
    if _AFTER_THE_QUESTION.search(question.text.strip()):
        return "Something follows the question, which could change what it asks"
    given = _numbers(question.text)
    usual = {Fraction(n) for n in (1, 2, 12, 100)}
    allowed = given | usual | {100 - n for n in given} | {100 + n for n in given}
    return ("The working uses a number that the wording does not give"
            if _numbers(question.formula) - allowed else "")


def _numbers(text: str) -> set[Fraction]:
    return {Fraction(n) for n in re.findall(r"\d+(?:\.\d+)?", text.replace(",", ""))}


_NAMES = ("Asha", "Ravi", "Meena", "Imran", "Kavya", "Joseph", "Farah", "Dev")
_ITEMS = ("school bag", "cricket bat", "table fan", "raincoat", "pressure cooker", "bicycle",
          "study lamp", "pair of shoes")


def _discount(r):
    price, off = r.randrange(200, 5000, 20), r.randrange(5, 60, 5)
    return (f"A {r.choice(_ITEMS)} marked at ₹{price} is sold at a discount of {off}%. "
            "What is the selling price in rupees?", Fraction(price * (100 - off), 100))


def _rise(r):
    pay, up = r.randrange(8000, 40000, 100), r.randrange(3, 25)
    return (f"{r.choice(_NAMES)} earns ₹{pay} a month and gets a raise of {up}%. "
            "Find the new monthly salary in rupees.", Fraction(pay * (100 + up), 100))


def _what_percent(r):
    total, share = r.choice((25, 40, 50, 80, 200)), r.randrange(10, 95, 5)
    return (f"{r.choice(_NAMES)} scored {_plain(Fraction(total * share, 100))} out of {total} "
            "in a test. What percentage is this?", Fraction(share))


def _part(r):
    total, share = r.randrange(200, 1600, 20), r.randrange(15, 85, 5)
    return (f"In a school of {total} students, {share}% travel by bus. "
            "How many students travel by bus?", Fraction(total * share, 100))


def _remaining(r):
    pages, read = r.randrange(120, 600, 20), r.randrange(15, 85, 5)
    return (f"{r.choice(_NAMES)} has read {read}% of a book with {pages} pages. "
            "How many pages are left?", Fraction(pages * (100 - read), 100))


def _whole(r):
    whole, share = r.randrange(100, 2000, 20), r.randrange(5, 75, 5)
    return (f"If {share}% of a number is {whole * share // 100}, what is the number?",
            Fraction(whole))


def _profit(r):
    cost, gain = r.randrange(200, 4000, 20), r.randrange(5, 45, 5)
    return (f"A shopkeeper buys a {r.choice(_ITEMS)} for ₹{cost} and sells it for "
            f"₹{cost * (100 + gain) // 100}. Find the profit per cent.", Fraction(gain))


def _tax(r):
    bill, tax = r.randrange(300, 6000, 50), r.choice((5, 12, 18, 28))
    return (f"A bill comes to ₹{bill} before {tax}% GST is added. "
            "How much must be paid in all, in rupees?", Fraction(bill * (100 + tax), 100))


def _drop(r):
    before, fall = r.randrange(400, 9000, 20), r.randrange(5, 50, 5)
    return (f"The number of visitors to a museum fell from {before} to "
            f"{before * (100 - fall) // 100}. By what per cent did it fall?", Fraction(fall))


def _interest(r):
    money, rate, years = r.randrange(1000, 20000, 100), r.randrange(4, 13), r.randrange(2, 6)
    return (f"Find the simple interest in rupees on ₹{money} at {rate}% a year for "
            f"{years} years.", Fraction(money * rate * years, 100))


_PLANTED = {_discount: Skill.DISCOUNTS, _rise: Skill.CHANGE, _what_percent: Skill.PERCENTAGES,
            _part: Skill.PERCENTAGES, _remaining: Skill.PERCENTAGES, _whole: Skill.PERCENTAGES,
            _profit: Skill.PROFIT, _tax: Skill.DISCOUNTS, _drop: Skill.CHANGE,
            _interest: Skill.INTEREST}


def _plain(value: Fraction) -> str:
    """Write an exact value of up to two decimals without trailing zeros."""
    return f"{float(value):.2f}".rstrip("0").rstrip(".")


def planted_solver(rng: random.Random, n: int, skills: Collection[Skill] = tuple(Skill),
                   ) -> list[tuple[str, str, Skill]]:
    """Make n questions on these skills with known answers, of different kinds if possible."""
    if not 0 <= n <= len(_PLANTED):
        raise ValueError(f"Can plant at most {len(_PLANTED)} questions")
    kinds = [make for make, skill in _PLANTED.items() if skill in skills]
    chosen = rng.sample(kinds, n) if n <= len(kinds) else rng.choices(kinds, k=n)
    made = [(make(rng), _PLANTED[make]) for make in chosen]
    return [(text, _plain(answer), skill) for (text, answer), skill in made]


def planted_syllabus(rng: random.Random) -> str:
    """Make a question that clearly does not belong in a Class 8 percentages paper."""
    a, b = rng.randrange(2, 10), rng.randrange(11, 60)
    return rng.choice((
        f"Differentiate {a}x^3 + {b}x with respect to x.",
        f"Evaluate the integral of {a}x^2 from 0 to {b}.",
        f"A ladder makes an angle of {b} degrees with the ground. Use sine to find the height "
        f"it reaches if it is {a} metres long.",
        f"Find the determinant of the 2 by 2 matrix with rows ({a}, {b}) and ({b}, {a}).",
        f"Two dice are thrown {a} times. What is the probability that every total is seven?",
        f"Solve for x: log(x) + log({a}) = log({b}).",
        f"Find the complex roots of x^2 + {a}x + {b} = 0.",
        f"A stone is dropped from {b} metres. How long does it take to land if g = 9.8 m/s^2?",
    ))
