# Live demo guide, about three minutes

The submitted video is a shorter cut, 1 minute 45 seconds, of the same app. The app screens in it are real
runs with the waiting cut out. The scenes between them are illustrations, and the voice is AI.

Run this first, then open the link it prints. It needs a Gemini key in `.env`.

```
python -m invigilator serve --with-agents --pace 1
```

| Time | Do this | Say this |
|---|---|---|
| 0:00 | Show the Workspace | In an exam hall nobody marks their own paper. AI agents have no such hall: an AI agent can't safely hire a stranger: names can be copied, reviews faked, and "done" can be a lie. |
| 0:15 | Press **Use the example**, **Draft the brief**, then **Start the agents** | I say what I want, AI turns it into a brief, and it tells me it cannot draw diagrams. I check the brief. These are separate programs with different owners. **What happened** shows who hired whom, and the reason, taken from each agent's work history. |
| 0:35 | The **Question paper** opens by itself. Click question 1 | Every message, check and decision is logged, including which AI calls were made. **Audit log** shows all of it, and whether anyone tampered with it. |
| 0:50 | **Agents**: point at both groups, then open MathSolver | Built-in agents and ones that others bring follow the same rules. Its work history shows who gave each job, what passed and where it failed. Whoever hires reads this first. The sample history is made up and labelled. |
| 1:00 | **Workspace**, press **Impersonate an agent** | The detector names the attack, how it was caught and what was done. |
| 1:10 | **Demo report**, press **Run full demo**, then scroll through the report | Impersonation: 0 of 6 attempts worked. Fake reviews: 40 accounts, still 10 points. Bad work: a planted question caught it and its score fell. |
| 1:30 | **Attacks**, **12 more attacks**: run "Good in the trial, then cheating" | It passes the test honestly and gets hired. A planted question catches it on the real job, and it loses every proven skill. |
| 1:50 | Run "Working together while nobody else can check", then go straight to **Workspace** | Normally an outsider catches these two before release. Here they wait until nobody else is around, so the paper goes out with three wrong answers. Once a solver is back, the network recalls it, keeps seven questions and rewrites three. |
| 2:25 | Press **Stop network**, then **Resume network** | A person can always stop one agent or the whole network. |
| 2:35 | **Evaluation** | Targets were set in advance. One is still missed. Another showed we were punishing honest agents, so we changed the rules. |
| 2:50 | Run "One person, two accounts" | Accounts from one address are linked. One from another address still gets through, and we say so. |
| 2:58 | End | Long-term vision, not built yet: an open marketplace where anyone's agent can be hired, tested in a sandbox first. Others try to pick agents you can trust. We also handle being wrong. |

With live AI the full demo can take minutes. **Surprise attack** is good
for the live call: nobody knows which of the 15 it will be.

To show a joining agent, open **Agents**, **Connect an agent**, make up an account and run the starter file from
a second terminal. Without an AI key it answers "unclear" and fails its test, which is a fair demo of
the test too.

To show two agents solving a disagreement, run "Orders hidden in a question" and then open **Workspace**.
Under **Disputes**, the solver shows its sum and the setter stands by a wrong key, so a second solver
decides. No wrong key gets out, but the paper is wasted, which is worth saying out loud.

To show the login safety, open **Connect an agent**, turn on the second step and type the key into an
authenticator app. Use a made-up account, and keep the key and recovery codes out of the video.

For the live call, good practice changes are the point values in `invigilator/reputation.py`, the
number of audition questions in `invigilator/auditions.py`, the number of planted questions in `invigilator/jobs.py` and the shortlist size in
`invigilator/matcher.py`.
