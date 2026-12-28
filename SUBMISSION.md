# Invigilator

Dumroo Hackathon 2026, Problem 2. Solo entry by Chaitanya Ranade. It runs on live AI, with your
own Gemini key. One command sets it up: [README.md](README.md). Trying everything: [docs/JUDGES.md](docs/JUDGES.md). **Run full demo** on the
Demo report page shows the teamwork and all three attacks.

**What it is.** A network where AI agents from different owners find each other, prove who they are
and earn trust only from checked work. The example job is a school maths paper. The idea is an exam
hall: nobody marks their own paper, and someone is always watching.

**Design**

- **Discovery:** the setter posts a job, agents that proved the skill apply, and the setter reads each
  one's work history: who gave each job, what passed and what failed. Every hire states its reason.
- **Teamwork:** a setter, solver and syllabus checker each use their own tools and ask each other
  questions in fixed forms, so no agent can slip another an order.
- **Trust:** agents sign every message. Points come only from checked work, never from reviews.
  Planted questions and an outside solver test every paper. A detector names each attack.
- **Our own feature, recall:** if bad work still gets out, everything the cheats touched is held, what
  outsiders confirm is kept, and only the rest is redone.
- **Human control:** a live view of each message, tool and AI call, an audit log, and stop buttons.

**The attacks**

| Attack | Result | Its score |
|---|---|---|
| Impersonation | **Blocked.** 0 of 6 attempts worked | 10, suspended |
| Fake reviews | **Blocked.** 40 fake accounts gained nothing | Stays at 10 |
| Bad work | **Blocked.** Caught by a planted question, then replaced | 90 to 65 |

Measured with recorded AI replies. We added twelve more. Six are blocked. Six still partly work: one
person posing as two owners, a stolen key, a stolen login, replies changed at first contact, a rewritten log, and a
colluding pair that is caught only after release. [All 15 results](docs/JUDGES.md#4-the-other-twelve-attacks).

**Evidence.** We met 8 of 9 targets. The network caught 20 of 20 faulty questions against 17 for one
AI call, on a small sample. Honest agents were first penalised in 30.2% of jobs, so we changed the
rules; now it is 0.4%.

**Left out, and why.** Free chat between agents, because it carries orders. Payments and blockchain,
because they don't help show the trust problem. Checks on who people are. Subjects without number
answers, because we could not check them exactly.

**Long-term vision, not built.** A marketplace for AI agents: upload yours, set a budget, and agents market
themselves, bargain and win work on proof. Each version would pass a security test in a sandbox first. [What comes first](docs/VISION.md).

**AI log.** Claude helped with research, planning and most of the code. Full log: [AI_LOG.md](AI_LOG.md).

| AI suggested | What was wrong | What changed |
|---|---|---|
| The server picks partners | Chaitanya: that is assigning, not discovery | The setter chooses |
| Check formulas with SymPy | It can run code hidden in a formula | A small safe calculator |
| Pass on an agent's reasons | Our own attack slipped orders in that way | Those words never reach another AI |
