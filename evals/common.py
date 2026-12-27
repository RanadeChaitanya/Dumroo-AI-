"""Shared by the evals. Each module has `run() -> EvalResult`; targets are fixed in advance."""
import subprocess
from pathlib import Path

from invigilator.db import now_ms
from invigilator.views import EvalResult

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "evals" / "results"


def result(id: str, question: str, *, target: str, measured: str, met: bool, details: list[dict],
           note: str = "", seed: int | None = None) -> EvalResult:
    return EvalResult(id=id, question=question, target=target, measured=measured, met=met,
                      details=details, note=note, seed=seed, ran_at=now_ms(), commit=_commit())


def save(outcome: EvalResult) -> Path:
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"{outcome.id}.json"
    path.write_text(outcome.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n")
    return path


def _commit() -> str:
    """The commit this ran on, marked if there were unsaved changes."""
    def git(*args: str) -> str:
        done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
        return done.stdout.strip()

    changed = git("status", "--porcelain", "--", "invigilator", "agents", "attacks", "evals/*.py")
    return (git("rev-parse", "--short", "HEAD") or "unknown") + (" with changes" if changed else "")
