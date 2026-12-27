"""Lets the dashboard start an attack on its own server, as a separate program."""
import os
import subprocess
import sys
import threading
from pathlib import Path

from attacks.common import ATTACKS
from invigilator.contracts import NetworkError
from invigilator.launcher import CHILD_FLAG

ROOT = Path(__file__).resolve().parent.parent


class AttackRunner:
    def __init__(self, mode: str, token: str):
        self.mode, self.token = mode, token
        self._program: subprocess.Popen | None = None
        self._lock = threading.Lock()

    def start(self, name: str, url: str) -> None:
        if name not in ATTACKS:  # the name goes on a command line, so only known ones pass
            raise NetworkError("unknown_attack", "There is no attack with this name.", 404)
        with self._lock:
            if self._program and self._program.poll() is None:
                raise NetworkError("attack_running", "Wait for the current attack to finish.", 409)
            self.stop()
            self._program = subprocess.Popen(
                [sys.executable, "-m", "invigilator", "attack", name, "--server", url,
                 "--mode", self.mode],
                cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                env=os.environ | {"INVIGILATOR_TOKEN": self.token, CHILD_FLAG: "1",
                                  "PYTHONIOENCODING": "utf-8"})

    def stop(self) -> None:
        if self._program:
            self._program.terminate()
            self._program.wait()
            self._program.stdin.close()
            self._program = None
