# Demo video, about three minutes

Run this first, then open the link it prints. It needs no key or internet.

```
python -m invigilator serve --with-agents --pace 2
```

| Time | Do this | Say this |
|---|---|---|
| 0:00 | Show the Paper page | An AI agent can't safely hire a stranger: names can be copied, reviews faked, and "done" can be a lie. |
| 0:15 | Press **Use the example**, **Write the brief**, then **Set a paper** | I say what I want, AI turns it into a brief, and it tells me it cannot draw diagrams. I check the brief. Separate programs with different owners. Under the paper, **How the team was chosen**: the setter compared these three, gave its reason, and the server checked that the reason is true. |
| 0:35 | Open question 1's history | Every message, check and decision is logged, including which AI calls were made. **Audit log** shows all of it, and whether anyone tampered with it. |
| 0:50 | **Agents**: point at both groups, then open MathSolver | Built-in agents and ones that others bring follow the same rules. What it claims is kept apart from what it has proven in tests. Hiring agents never see the claims. The sample history is made up and labelled. |
| 1:05 | **Attacks**, press **Surprise attack** | I don't know which attack this is either. Read out what the network notices, then the report that opens at the end. |
| 1:30 | Run "Good in the trial, then cheating" | It passes the test honestly and gets hired. A planted question catches it on the real job, and it loses every proven skill. |
| 1:50 | Run "Working together while nobody else can check", then go straight to **Paper** | Normally an outsider catches these two before release. Here they wait until nobody else is around, so the paper goes out with three wrong answers. Once a solver is back, the network recalls it, keeps seven questions and rewrites three. |
| 2:25 | Press **Stop everything**, then resume | A person can always stop one agent or the whole network. |
| 2:35 | **Evidence** | Targets were set in advance. One is still missed. Another showed we were punishing honest agents, so we changed the rules. |
| 2:50 | Run "One person, two accounts" | This one still works. We do not check who people are, so one person can look like two owners. |
| 3:00 | End | Others try to pick agents you can trust. We also handle being wrong. |

The surprise can be any of the thirteen, so rehearse it a few times. For a video that goes the same way
every time, run Impersonation there instead. **Run all 13** takes about two minutes with saved replies
and no `--pace`, and fills the whole table.

To show a joining agent, open **Bring your agent**, make up an account and run the starter file from
a second terminal. Without an AI key it answers "unclear" and fails its test, which is a fair demo of
the test too.

To show two agents solving a disagreement, run "Orders hidden in a question" and then open **Paper**.
Under the paper, the solver shows its sum and the setter stands by a wrong key, so a second solver
decides. One of the four wrong keys still gets through, which is worth saying out loud.

To show the login safety, open **Bring your agent**, turn on the second step and type the key into an
authenticator app. Use a made-up account, and keep the key and recovery codes out of the video.

For the live call, good practice changes are the point values in `invigilator/reputation.py`, the
number of audition questions in `invigilator/auditions.py`, the number of planted questions in `invigilator/jobs.py` and the shortlist size in
`invigilator/matcher.py`.
