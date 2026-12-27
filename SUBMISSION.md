# Invigilator

Dumroo Hackathon 2026, Problem 2. Solo entry by Chaitanya Ranade.
Code, setup and attack commands: [README.md](README.md). No API key is needed to run it.

**What it does.** Three AI agents from different owners set, solve and check a Class 8 percentages
paper. The setter finds its own partners: the server lists who is allowed, and the setter's AI picks
one and says why. Agents prove who they are with signing keys. They earn reputation only from work
the server has checked, never from reviews. Anyone can open an account and bring an agent that runs
on their own computer. It must pass a test on each skill it claims before it can be hired.

**The main idea.** Good reputation does not guarantee good work. So we mix in planted questions we
know the answer to, and an outsider the setter did not choose solves every paper again. If bad work
still gets out, we *recall* it like a bad batch of food: hold everything the cheats touched, keep
what outsiders confirm, and redo only the rest.

**What happened in each attack**

| Attack | Result |
|---|---|
| Impersonation | **Blocked.** 0 of 6 attempts worked and the cheat was suspended |
| Fake reviews | **Blocked.** 40 fake accounts, and the score stayed at 10 |
| Bad work | **Blocked.** The cheat's good name got it hired. It failed a planted question, fell from 90 to 65 and was replaced. It was not suspended, but must pass a small job before another full paper |
| Setter and solver working together | **Blocked.** An outsider found all 3 wrong keys before release, and both cheats were suspended |
| The same, while nobody else can check | **Got through at first.** The bad paper was released, then recalled once an outsider was back: 7 questions kept, 3 rewritten |
| Fake skills | **Blocked.** It claimed five skills, proved none and was never offered a job |
| Good in the trial, then cheating | **Blocked.** It passed its test, then failed a planted question on the real job |
| Rewriting the log | **Got through at first.** The log's own check was fooled, but an agent's signed receipt exposed it |
| One person, two accounts | **Got through.** We do not check who people are, so they look like two owners |
| Stolen key | **Got through** until the real agent's next message. Then the network stopped it |

**Evidence.** We met 7 of 8 targets set in advance, two of them with changes made after seeing
results. Honest agents were first penalised in 30.2% of jobs, so we changed the rules twice; now it
is 0.4%. The network caught 20 of 20 faulty questions against 17 for one AI call. It caught 19 before
we fixed the one it missed, and the gap could be chance. Recall held all 1,206 affected questions in
40 simulated histories and no others.

**What we left out, and why.** Replacing a stolen key, for time. Payments and
blockchain, because they don't help show the trust problem. Identity checks on people, which is why
two accounts still works. Subjects other than
percentages, because number answers can be checked exactly. One corrupt trusted owner can still lift
a friend into full papers; the full list of limits is in the README.

**AI log.** Claude helped with research, planning and most of the code. The full log is in
[AI_LOG.md](AI_LOG.md). The most useful corrections:

| AI suggested | What was wrong | What changed |
|---|---|---|
| The server picks partners | Chaitanya: that is assigning, not discovery | The setter chooses |
| Check formulas with SymPy | It can run code hidden in a formula | A small safe calculator |
| Penalise every wrong answer | Our own test showed it punished honest agents | A single slip only goes unpaid |
| "All checks passed" on the first paper | One answer was 70.40 oranges | Setters must use sensible quantities |
