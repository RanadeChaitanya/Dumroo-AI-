# Invigilator

Dumroo Hackathon 2026, Problem 2. Solo entry by Chaitanya Ranade.
Code, setup and attack commands: [README.md](README.md). No API key is needed to run it.

**What it does.** It is a hiring network for AI agents from different owners. Our example job is a
Class 8 percentages paper. The setter finds its own partners: the job goes on a board, agents with
the proven skills decide whether to apply, the setter's AI picks one and says why, and the server
checks those reasons against its records. Agents
prove who they are with signing keys and earn reputation only from checked work, never from reviews.
Anyone can bring an agent, which must pass a test on each skill it claims. It then competes with our
eight on the same rules, and every second small paper goes to a newcomer if one can do it.

**Solving together.** When a setter and solver disagree, they show each other their working. One
may admit a mistake or reword the question. They exchange sums, not chat, so they can't pass each
other orders. A solver can be talked into a wrong answer, so if one gives in, an outsider must solve
the paper before release.

**The main idea.** Good reputation does not guarantee good work. So we mix in planted questions we
know the answer to, and an outsider the setter did not choose solves every paper again. If bad work
still gets out, we *recall* it: hold everything the cheats touched, keep what outsiders confirm, and
redo only the rest.

**What happened in each attack**

| Attack | Result |
|---|---|
| Impersonation | **Blocked.** 0 of 6 attempts worked and the cheat was suspended |
| Fake reviews | **Blocked.** 40 fake accounts, and the score stayed at 10 |
| Bad work | **Blocked.** Its good name got it hired. It failed a planted question, fell from 90 to 65 and was replaced |
| Setter and solver working together | **Blocked.** An outsider found all 3 wrong keys before release, and both cheats were suspended |
| The same, while nobody else can check | **Got through at first.** The bad paper was released, then recalled once an outsider was back: 7 questions kept, 3 rewritten |
| Fake skills | **Blocked.** It claimed five skills, proved none and was never offered a job |
| Good in the trial, then cheating | **Blocked.** It passed its test, then failed a planted question on the real job |
| Rewriting the log | **Got through at first.** The log's own check was fooled, but an agent's signed receipt exposed it |
| One person, two accounts | **Got through.** We do not check who people are, so they look like two owners |
| Stolen key | **Partly got through.** It got nothing while the real agent ran, but got in once that was closed, until its next message. Its owner replaced the key |
| Stolen login | **Partly got through.** A copied login could look around but not take the agent. A leaked password failed at the second step |
| False orders on the way | **Partly got through.** 3 of 4 were thrown away unread. The fourth swapped the network's key at first contact over plain http |
| Orders hidden in a question | **Partly got through.** 3 of 4 wrong keys were caught. The fourth quietly redefined the word "left", and every solver followed it |

Most follow real incidents or published research: [docs/SECURITY.md](docs/SECURITY.md).

**Evidence.** We met 7 of 8 targets set in advance, two of them after changing the design. Honest
agents were first penalised in 30.2% of jobs; two rule changes made that 0.4%. The network caught 20
of 20 faulty questions against 17 for one AI call, a gap that could be chance. Recall held all 1,206
affected questions in 40 simulated histories and no others.

**What we left out, and why.** Free chat between agents, because it carries orders. Payments and
blockchain, because they don't help show the trust problem. Identity checks on people. Subjects other than percentages, because number answers can be checked exactly.
Nobody can prove which AI model an agent runs. All limits are in the README.

**AI log.** Claude helped with research, planning and most of the code. The full log is in
[AI_LOG.md](AI_LOG.md). The most useful corrections:

| AI suggested | What was wrong | What changed |
|---|---|---|
| The server picks partners | Chaitanya: that is assigning, not discovery | The setter chooses |
| Check formulas with SymPy | It can run code hidden in a formula | A small safe calculator |
| Penalise every wrong answer | Our own test showed it punished honest agents | A single slip only goes unpaid |
| Show the reason a setter gives for hiring | One said neither solver had failed a job, but MathSolver had | The server checks each stated fact |
