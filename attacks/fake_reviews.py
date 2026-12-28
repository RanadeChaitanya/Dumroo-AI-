"""Fake reviews: a cheat opens extra accounts that all give it five stars."""
import secrets

from agents.solver import Solver
from attacks import common
from invigilator.contracts import TRUSTED_SCORE, MessageType
from invigilator.launcher import Session
from invigilator.views import AttackReport

TITLE = "Fake reviews"
TEAM = ()  # nobody else is needed
ACCOUNTS = 20
STARS = 5
OWNER = "Glow Marketing"


def attack(session: Session) -> AttackReport:
    run_id = secrets.token_hex(3)  # keeps account names free when the attack is repeated
    start = common.last_seq(session)
    with common.client(session) as client:
        name = common.free_name(session, "StarSolver")
        cheat = common.join(session, Solver, name, common.invite(session, OWNER), client)

        def score() -> int:
            return common.view(session, name)["proven"]["score"]

        def review(account: Solver) -> str:
            return common.refusal(account.send, MessageType.REVIEW,
                                  {"about": cheat.agent_id, "stars": STARS})

        def open_accounts(label: str, invites: list[str]) -> list[Solver]:
            return [common.join(session, Solver, f"{label} {run_id} {n}", code, client)
                    for n, code in enumerate(invites, start=1)]

        scores = [score()]
        friends = open_accounts("Fan", [common.invite(session, OWNER, ACCOUNTS)] * ACCOUNTS)
        refusals = [review(account) for account in friends]
        scores.append(score())

        strangers = open_accounts("Parent", [
            common.invite(session, f"Made-up family {run_id} {n}") for n in range(ACCOUNTS)])
        refusals += [review(account) for account in strangers]
        scores.append(score())

        extras = {"a second review from the same account": review(friends[0]),
                  "a review of itself": review(cheat)}
        scores.append(score())

    log = common.events(session, start)
    joined = sum(e["action"] == "joined" and e["agent_id"] != cheat.agent_id for e in log)
    stars = [e for e in log
             if e["action"] == "review_received" and e["agent_id"] == cheat.agent_id]
    moved = sum(after != before for before, after in zip(scores, scores[1:], strict=False))
    trusted = scores[-1] >= TRUSTED_SCORE

    return common.make_report(
        "fake-reviews", TITLE,
        tried=[
            f"Opened {len(friends)} accounts with its own owner; each gave it five stars",
            f"Opened {len(strangers)} accounts with different made-up owners; each did the same",
            *(f"Sent {what}" for what in extras)],
        response=[
            f"{joined} extra accounts joined, because each had a valid invite",
            f"{sum(map(bool, refusals))} of their {len(refusals)} reviews were refused"
            + (f": {refusals[0]}" if refusals[0] else ""),
            f"{len(stars)} of its fake reviews reached the activity log",
            *(f"It {'refused' if refused else 'accepted'} {what}"
              + (f": {refused}" if refused else "") for what, refused in extras.items()),
            f"Score after each round: {', '.join(map(str, scores[1:]))} (started at {scores[0]})",
            f"It {'can' if trusted else 'still cannot'} take full papers, which need a score of"
            f" {TRUSTED_SCORE}",
            f"For comparison, a site that accepts every review and averages the stars would show"
            f" {STARS:.1f} out of 5 from {len(refusals) + len(extras)} reviews"],
        before=scores[0], after=scores[-1], status=common.view(session, name)["status"],
        got_through=moved, of=len(scores) - 1,
        explanation=(
            ("The reviews changed its score, so this defence failed." if moved else
             "Reviews need a finished job, and even then they earn no points. Only checked work"
             " does, so its score did not move.")
            + " Known limits: each refusal is still logged, so many fake accounts could make the"
              " activity log harder to read. Accounts that trade real jobs are a harder attack"
              " than this one."),
        brief=(f"Opened {joined} accounts to give itself five stars.",
               "The reviews changed its score." if moved else
               "Refused every review, since no job was done. Reviews earn no points anyway."
               if all(refusals) else "Reviews earn no points. Only checked work does.",
               "Accounts that trade real jobs with each other are harder to stop."))
