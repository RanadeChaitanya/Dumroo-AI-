"""Starts a temporary server and its agents as separate programs, and always stops them."""
import contextlib
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx

from invigilator.seed import PROFILES, base_name

ROOT = Path(__file__).resolve().parent.parent
TEAM = ("PaperSetter", "MathSolver", "SyllabusDesk", "BackupSolver")
# InterestSolver has no sample history: it starts from nothing, like an agent someone brings
EVERYONE = (*TEAM, "ChapterSetter", "CrossSolver", "ClassGuide", "InterestSolver")
START_SECONDS = 90  # Python can take many seconds to start on a busy Windows machine
CHILD_FLAG = "INVIGILATOR_CHILD"


class Operator:
    """The person in charge, over HTTP. Never give this token to an agent."""

    def __init__(self, url: str, token: str):
        self.url, self.token = url, token
        self._client = httpx.Client(base_url=url, headers={"X-Operator-Token": token},
                                    timeout=15, trust_env=False)

    def get(self, path: str, **params):
        return self._reply(self._client.get(path, params=params))

    def post(self, path: str, data: dict | None = None):
        return self._reply(self._client.post(path, json=data or {}))

    @staticmethod
    def _reply(response: httpx.Response):
        if response.is_error:
            raise RuntimeError(f"{response.request.url.path} answered HTTP "
                               f"{response.status_code}: {response.text[:300]}")
        return response.json()

    def close(self) -> None:
        self._client.close()


class Session:
    """`with Session() as s:` gives a running network. `s.operator` controls it.

    Pass `url` and `token` to use a server that is already running. Only the agents started here
    are stopped at the end.
    """

    def __init__(self, team: tuple[str, ...] = TEAM, *, mode: str = "", port: int = 0,
                 url: str = "", token: str = "", share: str = ""):
        if bool(url) != bool(token):
            raise ValueError("To use a running server, give both its URL and its operator token")
        self.team, self.port, self.share = team, port, share
        self.mode = mode or os.environ.get("INVIGILATOR_MODE", "live")
        self.url, self.token, self.attached = url, token, bool(url)
        self.operator: Operator | None = None
        self._programs: list[tuple[str, subprocess.Popen]] = []

    def __enter__(self) -> "Session":
        self._folder = tempfile.TemporaryDirectory(prefix="invigilator-",
                                                   ignore_cleanup_errors=True)
        self.folder = Path(self._folder.name)
        try:
            if not self.attached:
                self._start_server()
            self.operator = Operator(self.url, self.token)
            self._wait("the server", self._server_ready)
            for name in self.team:
                self.start_agent(name)
            self.wait_for(*self.team)
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, *_) -> None:
        self.close()

    def _start_server(self) -> None:
        if not self.port:
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                self.port = probe.getsockname()[1]
        self.url, self.token = f"http://127.0.0.1:{self.port}", secrets.token_urlsafe(24)
        self._start("server", ["serve", "--port", str(self.port), "--mode", self.mode,
                               "--db", str(self.folder / "network.db"), "--demo",
                               *(["--share", self.share] if self.share else [])],
                    INVIGILATOR_TOKEN=self.token)

    def start_agent(self, name: str, *, owner: str = "", role: str = "",
                    program: str = "") -> None:
        """Start one agent. `program` is a class such as `attacks.bad_work:LazySolver`."""
        owner = owner or PROFILES[base_name(name)]["owner"]
        code = self.operator.post("/api/invites", {"owner": owner, "uses": 1})["code"]
        command = ["agent", "--name", name, "--url", self.url, "--mode", self.mode]
        if role:
            command += ["--role", role]
        if program:
            command += ["--program", program]
        self._start(name, command, INVIGILATOR_INVITE=code)

    def wait_for(self, *names: str) -> None:
        self._wait(f"agents to join: {', '.join(names)}", lambda: set(names) <= {
            a["claim"]["name"] for a in self.operator.get("/api/state")["agents"] if a["online"]})

    def logs(self, lines: int = 15) -> str:
        """The end of every program's log, for when something goes wrong."""
        parts = []
        for path in sorted(self.folder.glob("*.log")):
            tail = path.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:]
            parts.append("\n".join([f"[{path.stem}]", *tail]))
        return "\n".join(parts)

    def _start(self, name: str, command: list[str], **secrets_for_child: str) -> None:
        # Secrets go through the environment, because command lines are visible to other programs
        env = {k: v for k, v in os.environ.items()
               if k not in ("INVIGILATOR_TOKEN", "INVIGILATOR_INVITE")}
        env |= {"PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1", CHILD_FLAG: "1"}
        env |= secrets_for_child
        with open(self.folder / f"{name}.log", "ab") as output:
            program = subprocess.Popen([sys.executable, "-m", "invigilator", *command], cwd=ROOT,
                                       env=env, stdin=subprocess.PIPE, stdout=output,
                                       stderr=subprocess.STDOUT)
        self._programs.append((name, program))

    def _server_ready(self) -> bool:
        try:
            self.operator.get("/api/state")
        except httpx.TransportError:
            return False
        return True

    def _wait(self, what: str, ready) -> None:
        deadline = time.monotonic() + START_SECONDS
        while not ready():
            for name, program in self._programs:
                if program.poll() is not None:
                    raise RuntimeError(f"{name} stopped early.\n{self.logs()}")
            if time.monotonic() > deadline:
                raise RuntimeError(f"Gave up waiting for {what}.\n{self.logs()}")
            time.sleep(0.1)

    def _sign_out(self) -> None:
        """Tell a server that keeps running, so it offers no more work to programs that ended."""
        mine = {name for name, _ in self._programs}
        for agent in self.operator.get("/api/state")["agents"]:
            if agent["claim"]["name"] in mine and agent["status"] == "active":
                self.operator.post(f"/api/agents/{agent['agent_id']}/stop",
                                   {"reason": "Its program has ended"})

    def close(self) -> None:
        if self.operator:
            if self.attached:
                with contextlib.suppress(httpx.HTTPError, RuntimeError):  # still stop the programs
                    self._sign_out()
            self.operator.close()
        for _, program in reversed(self._programs):
            program.terminate()
        for _, program in self._programs:
            try:
                program.wait(timeout=5)
            except subprocess.TimeoutExpired:
                program.kill()
                program.wait()
            program.stdin.close()
        self._programs.clear()
        self._folder.cleanup()


def leave_with_parent() -> None:
    """If the program that started this one dies, even by force, stop too."""
    if not os.environ.get(CHILD_FLAG):
        return

    def watch() -> None:
        try:
            os.read(0, 1)  # returns only when the parent's end of the pipe closes
        finally:
            os._exit(0)

    threading.Thread(target=watch, daemon=True).start()
