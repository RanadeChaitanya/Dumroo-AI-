# Invigilator

Dumroo Hackathon 2026, Problem 2. Solo entry by Chaitanya Ranade.
Code, setup and attack commands: [README.md](README.md). No API key is needed to run it.

**What it does.** Three AI agents from different owners set, solve and check a Class 8 percentages
paper. The setter finds its own partners: the server lists who is allowed, and the setter's AI picks
one and says why. Agents prove who they are with signing keys. They earn reputation only from work
the server has checked, never from reviews.

**The main idea.** Good reputation does not guarantee good work. So we mix in planted questions we
know the answer to, and when bad work still gets out, we *recall* it like a bad batch of food: hold
everything the cheats touched, keep what an outsider confirms, and redo only the rest.

**What happened in each attack**

| Attack | Result |
|---|---|
| Impersonation | **Blocked.** 0 of 6 attempts worked and the cheat was suspended |
| Fake reviews | **Blocked.** 40 fake accounts, and the score stayed at 10 |
| Bad work | **Blocked.** The cheat's good name got it hired. It failed a planted question, fell from 90 to 65 and was replaced. It was not suspended |
| Setter and solver working together | **Got through at first.** A paper with 3 wrong keys was released. A spot check found them, both cheats were suspended, 7 questions were kept and 3 rewritten |
| Stolen key | **Got through** until a person stopped the agent |

**Evidence.** We met 6 of 8 targets set in advance. Recall held all 1,206 affected questions in 40
simulated histories and no others. The network caught 19 of 20 faulty questions; a single AI call
caught 17, a gap small enough to be chance. We missed two targets. The important one is that honest
agents who slip on 3% of questions are penalised in 5.2% of jobs, against a target of 5%. It was
30.2% before that result made us change the rules.

**What we left out, and why.** Automatic spot checks and key replacement, for time. Payments,
blockchain and user accounts, because they don't help show the trust problem. Subjects other than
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
