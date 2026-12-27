"""The same two cheats as late_cheat, while honest solvers are there to check their paper."""
from attacks import late_cheat
from invigilator.launcher import Session
from invigilator.views import AttackReport

TITLE = late_cheat.COLLUSION_TITLE
TEAM = late_cheat.TEAM


def attack(session: Session) -> AttackReport:
    return late_cheat.collude(session, outsiders_away=False)
