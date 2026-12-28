"""Commands. Run `python -m invigilator --help`."""
import argparse
import importlib
import logging
import os
import secrets
import sys
import time
import webbrowser
from pathlib import Path

import httpx

from attacks.common import ATTACKS
from evals import EVALS
from invigilator import llm
from invigilator.launcher import EVERYONE, TEAM, Operator, Session, leave_with_parent
from invigilator.seed import PROFILES, base_name

MODES = ("live", "record", "replay")
PROGRAMS = {"setter": "agents.setter:Setter", "solver": "agents.solver:Solver",
            "syllabus": "agents.syllabus:SyllabusChecker"}
PAPER_SECONDS = {"replay": 90}  # other modes wait longer, because real AI calls are slow
QUIET = {"joined", "message_accepted", "job_accepted", "result_received", "shortlisted", "applied"}


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")  # older Windows consoles have no ₹
    leave_with_parent()
    args = build_parser().parse_args()
    try:
        return args.run(args) or 0
    except KeyboardInterrupt:
        return 130


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m invigilator")
    commands = parser.add_subparsers(required=True, metavar="command")

    def command(run, name: str, help: str) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, help=help)
        sub.set_defaults(run=run)
        return sub

    def add_mode(sub: argparse.ArgumentParser) -> None:
        sub.add_argument("--mode", choices=MODES,
                         default=os.environ.get("INVIGILATOR_MODE", "live"),
                         help="live asks Gemini (default); the others are for the tests")

    sub = command(serve, "serve", "start the server and dashboard")
    add_mode(sub)
    sub.add_argument("--port", type=int, default=8000)
    sub.add_argument("--db", default=":memory:", help="file to keep the data in")
    sub.add_argument("--demo", action="store_true", help="give the demo agents sample history")
    sub.add_argument("--with-agents", action="store_true",
                     help="also start the demo agents, on a temporary database")
    sub.add_argument("--open", action="store_true",
                     help="with --with-agents, open the dashboard in your browser")
    sub.add_argument("--share", default="", metavar="ADDRESS",
                     help="also serve agents and owners over HTTPS at this computer's IP address")
    sub.add_argument("--pace", type=float, choices=range(11), default=0, metavar="SECONDS",
                     help="wait this long (0 to 10) before each saved AI reply, to follow a demo")

    sub = command(demo, "demo", "three agents make one paper, start to finish")
    add_mode(sub)

    command(record, "record", "run the demo with real AI calls and save the replies")

    sub = command(attack, "attack", "run an attack and report honestly what happened")
    add_mode(sub)
    sub.add_argument("name", choices=ATTACKS)
    sub.add_argument("--server", default=os.environ.get("INVIGILATOR_URL", ""),
                     help="attack a running server; needs INVIGILATOR_TOKEN")

    sub = command(evaluate, "eval", "measure the network against targets set in advance")
    add_mode(sub)
    sub.add_argument("names", nargs="*", metavar="name",
                     help=f"any of: {', '.join(EVALS)} (default: all)")

    sub = command(export, "export", "save everything that happened to one paper")
    sub.add_argument("paper", metavar="PAPER_ID")
    sub.add_argument("--server", default=os.environ.get("INVIGILATOR_URL",
                                                        "http://127.0.0.1:8000"),
                     help="a running server; needs INVIGILATOR_TOKEN")
    sub.add_argument("--out", type=Path, required=True, metavar="FILE")

    sub = command(agent, "agent", "start one agent and join a running server")
    add_mode(sub)
    sub.add_argument("--name", required=True)
    sub.add_argument("--role", choices=PROGRAMS, help="not needed for the demo agents")
    sub.add_argument("--program", default="", help="another agent class, as module:Class")
    sub.add_argument("--url", default="http://127.0.0.1:8000")
    sub.add_argument("--invite", default=os.environ.get("INVIGILATOR_INVITE", ""),
                     help="invite code, or set INVIGILATOR_INVITE")
    return parser


def serve(args) -> int | None:
    if args.mode == "live" and not llm.has_key():
        print("No GEMINI_API_KEY in .env, so the agents cannot think yet. Add it and start again.",
              file=sys.stderr, flush=True)
    os.environ["INVIGILATOR_PACE"] = str(args.pace)  # the agents and attacks it starts inherit it
    if args.with_agents:
        with Session(EVERYONE, mode=args.mode, port=args.port, share=args.share) as session:
            print(f"Dashboard: {session.url}/#token={session.token}\nPress Ctrl+C to stop.",
                  flush=True)
            if args.open:
                webbrowser.open(f"{session.url}/#token={session.token}")
            if args.share:
                _say_shared(args.share)
            while True:
                time.sleep(1)

    import uvicorn

    from invigilator.app import create_app
    from invigilator.db import Store

    token = os.environ.get("INVIGILATOR_TOKEN")
    if not token:
        token = secrets.token_urlsafe(24)
        print(f"Dashboard: http://127.0.0.1:{args.port}/#token={token}", flush=True)
    app = create_app(Store(args.db), mode=args.mode, demo=args.demo, operator_token=token)
    if args.share:
        from invigilator import share

        share.serve(app, args.share, Path.cwd())
        _say_shared(args.share)
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


def _say_shared(address: str) -> None:
    from invigilator.share import PORT

    print(f"For other computers: https://{address}:{PORT}/owner.html\n"
          f"Give them {Path.cwd() / 'invigilator-cert.pem'} as well.", flush=True)


def agent(args) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", stream=sys.stdout)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    from agents.base import Refused

    profile = PROFILES.get(base_name(args.name), {})
    role = args.role or profile.get("role")
    if not (role or args.program):
        print("Say what this agent does with --role.", file=sys.stderr)
        return 2
    module, name = (args.program or profile.get("program") or PROGRAMS[role]).split(":")
    program = getattr(importlib.import_module(module), name)
    with httpx.Client(base_url=args.url, timeout=15, trust_env=False) as client:
        worker = program(args.name, client, mode=args.mode,
                         description=profile.get("description", ""))
        try:
            worker.join(args.invite)
        except (Refused, httpx.TransportError) as error:
            print(f"Could not join: {error}", file=sys.stderr)
            return 1
        worker.run()
    return 1


def attack(args) -> int:
    from attacks import common

    token = os.environ.get("INVIGILATOR_TOKEN", "") if args.server else ""
    if args.server and not token:
        print("Set INVIGILATOR_TOKEN to the token in the dashboard link.", file=sys.stderr)
        return 2
    where = args.server or "a temporary network"
    print(f"Running {args.name} against {where} ({args.mode} mode)...", flush=True)
    common.show(common.run(args.name, mode=args.mode, url=args.server, token=token))
    return 0


def evaluate(args) -> int:
    from evals import common

    if unknown := [name for name in args.names if name not in EVALS]:
        print(f"No eval called {', '.join(unknown)}. Choose from: {', '.join(EVALS)}",
              file=sys.stderr)
        return 2
    os.environ["INVIGILATOR_MODE"] = args.mode  # for the evals that use AI
    failed = False
    for name in args.names or EVALS:
        try:
            module = importlib.import_module(EVALS[name])
        except ModuleNotFoundError as error:
            if error.name != EVALS[name]:
                raise
            print(f"\n{name}: not built yet", flush=True)
            failed = True
            continue
        started = time.monotonic()
        outcome = module.run()
        path = common.save(outcome)
        print(f"\n{outcome.id} {outcome.question} {'Met' if outcome.met else 'MISSED'}"
              f" ({time.monotonic() - started:.0f} s)\n  Target:   {outcome.target}\n"
              f"  Measured: {outcome.measured}\n  {outcome.note}\n"
              f"  Saved in {path.relative_to(common.ROOT).as_posix()}", flush=True)
    return int(failed)  # a missed target is a finding, not a crash


def export(args) -> int:
    from invigilator.export import export as save_paper

    token = os.environ.get("INVIGILATOR_TOKEN", "")
    if not token:
        print("Set INVIGILATOR_TOKEN to the token in the dashboard link.", file=sys.stderr)
        return 2
    operator = Operator(args.server, token)
    try:
        lines = save_paper(operator, args.paper, args.out)
    except (ValueError, RuntimeError, httpx.TransportError) as error:
        print(f"Could not export: {error}", file=sys.stderr)
        return 1
    finally:
        operator.close()
    print(f"Saved {lines} lines to {args.out}")
    return 0


def record(args) -> int:
    args.mode = "record"
    return demo(args)


def demo(args) -> int:
    print(f"Starting the server and {len(TEAM)} agents ({args.mode} mode)...")
    with Session(mode=args.mode) as session:
        before = _scores(session)
        paper_id = session.operator.post(
            "/api/papers", {"topic": "percentages", "school_class": 8, "count": 10})["paper_id"]
        paper = follow(session, paper_id, PAPER_SECONDS.get(args.mode, 400))
        after = _scores(session)
        if paper["status"] != "released":
            print(f"\nThe paper was not released (status: {paper['status']}).\n{session.logs()}")
            return 1
    print(f"\nClass {paper['school_class']} Mathematics: {paper['topic']}")
    for q in paper["questions"]:
        if q["status"] == "approved":
            print(f"{q['position']:>3}. {q['text']}  [{q['marks']}]\n     Answer: {q['answer']}")
    print("\nScores (they started from made-up sample history)")
    for name, score in after.items():
        print(f"  {name:<14}{before.get(name, 10):>4} to {score}")
    return 0


def follow(session: Session, paper_id: str, seconds: float) -> dict:
    """Print what happens to a paper as it happens. Returns the paper when it is finished."""
    seen, deadline = 0, time.monotonic() + seconds
    while True:
        state = session.operator.get("/api/state", after=seen, paper=paper_id)
        names = {a["agent_id"]: a["claim"]["name"] for a in state["agents"]}
        for event in state["events"]:
            seen = max(seen, event["seq"])
            if event["origin"] == "live" and event["action"] not in QUIET:
                who = names.get(event["agent_id"], "Network")
                what = event["action"].replace("_", " ")
                print(f"  {who}: {what}. {event['reason']}".rstrip(), flush=True)
        done = state["paper"]["status"] in ("released", "failed", "recalled")
        if done or time.monotonic() > deadline:
            return state["paper"]
        time.sleep(0.3)


def _scores(session: Session) -> dict[str, int]:
    return {a["claim"]["name"]: a["proven"]["score"]
            for a in session.operator.get("/api/state")["agents"]}


if __name__ == "__main__":
    sys.exit(main())
