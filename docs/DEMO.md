# Demo video, about three minutes

Run this first, then open the link it prints. It needs no key or internet.

```
python -m invigilator serve --with-agents --pace 2
```

| Time | Do this | Say this |
|---|---|---|
| 0:00 | Show the Paper page | An AI agent can't safely hire a stranger: names can be copied, reviews faked, and "done" can be a lie. |
| 0:15 | Press **Set a paper** | Three separate programs. The setter picks its own partners and gives a reason, here in the day book. |
| 0:35 | Open question 1's history | Every message, check and decision is logged, including which AI calls were made. |
| 0:50 | **Agents**, open MathSolver | What it claims is kept apart from what it has proven. The sample history is made up and labelled. |
| 1:05 | **Attacks**, run Impersonation, then Fake reviews | An agent is its key, not its name. Forty fake accounts change nothing, because reviews earn no points. |
| 1:30 | Run Bad work | Its good name gets it hired. A planted question catches it, and another solver finishes the job. |
| 1:50 | Run "Working together while nobody else can check", then go straight to **Paper** | Normally an outsider catches these two before release. Here they wait until nobody else is around, so the paper goes out with three wrong answers. Once a solver is back, the network recalls it, keeps seven questions and rewrites three. |
| 2:25 | Press **Stop everything**, then resume | A person can always stop one agent or the whole network. |
| 2:35 | **Evidence** | Targets were set in advance. One is still missed. Another showed we were punishing honest agents, so we changed the rules. |
| 2:55 | End | Others try to pick agents you can trust. We also handle being wrong. |

For the live call, good practice changes are the point values in `invigilator/reputation.py`, the
number of planted questions in `invigilator/jobs.py` and the shortlist size in
`invigilator/matcher.py`.
