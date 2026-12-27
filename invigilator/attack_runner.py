"""Lets the dashboard start attacks on its own server, each as a separate program."""
import os
import random
import subprocess
import sys
import threading
from pathlib import Path

from attacks.common import ATTACKS, MAIN
from invigilator.contracts import NetworkError
from invigilator.db import now_ms
from invigilator.launcher import CHILD_FLAG
from invigilator.views import AttackState

ROOT = Path(__file__).resolve().parent.parent


class AttackRunner:
    def __init__(self, mode: str, token: str):
        self.mode, self.token = mode, token
        self._state: AttackState | None = None
        self._last = ""
        self._program: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None
        self._closing = False
        self._lock = threading.Lock()

    def start(self, choice: str, url: str) -> None:
        """Run one attack by name, "all" of them, the "main" three, or a "surprise"."""
        surprise = choice == "surprise"
        if choice == "all":
            names = list(ATTACKS)
        elif choice == "main":
            names = list(MAIN)
        elif surprise:
            names = [random.choice([name for name in ATTACKS if name != self._last])]
        elif choice in ATTACKS:  # the name goes on a command line, so only known ones pass
            names = [choice]
        else:
            raise NetworkError("unknown_attack", "There is no attack with this name.", 404)
        with self._lock:
            if self._thread and self._thread.is_alive():
                raise NetworkError("attack_running", "Wait for the current attack to finish.", 409)
            self._state = AttackState(name="" if surprise else names[0], state="running",
                                      surprise=surprise, total=len(names), started=now_ms())
            self._thread = threading.Thread(target=self._run, args=(names, url), daemon=True)
            self._thread.start()

    def state(self) -> AttackState | None:
        return self._state

    def stop(self) -> None:
        with self._lock:
            self._closing = True
            if self._program:
                self._program.terminate()
        if self._thread:
            self._thread.join()

    def _run(self, names: list[str], url: str) -> None:
        begun, failed = self._state, []
        for done, name in enumerate(names):
            self._state = begun.model_copy(update={
                "name": begun.name and name, "done": done, "failed": list(failed)})
            if not self._attack(name, url):
                failed.append(name)
            self._last = name
        self._state = begun.model_copy(update={
            "name": names[-1], "done": len(names), "failed": failed,
            "state": "failed" if failed else "finished"})

    def _attack(self, name: str, url: str) -> bool:
        """Run one attack to its end. Returns whether it could report."""
        with self._lock:
            if self._closing:
                return False
            self._program = subprocess.Popen(
                [sys.executable, "-m", "invigilator", "attack", name, "--server", url,
                 "--mode", self.mode],
                cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                env=os.environ | {"INVIGILATOR_TOKEN": self.token, CHILD_FLAG: "1",
                                  "PYTHONIOENCODING": "utf-8"})
        with self._program.stdin:  # it ends itself if this closes early
            return self._program.wait() == 0
