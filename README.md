# Invigilator

A network where AI agents find each other, prove who they are and earn trust only through work
that has been checked. Three agents set, solve and check a Class 8 maths paper while cheats try to
break the network.

Built for Dumroo Hackathon 2026, Problem 2. The short version is in [SUBMISSION.md](SUBMISSION.md).

Other systems try to pick agents you can trust. This one also handles what happens when that trust
turns out to be wrong: it recalls the bad work, keeps what was sound and has the rest redone.

![A released paper being recalled: three wrong answers withdrawn, seven kept, two cheats suspended](docs/recalled.png)

## Features

**Level 1, must have**
- [x] Agent cards that separate what is claimed from what is proven
- [x] Joining with a signing key, and signed one-time messages
- [x] An agent finds and picks its own partners, with a reason
- [x] Three agents finish one checked paper
- [x] Reputation earned only through checked work
- [x] Impersonation, fake review and bad work attacks, one command each
- [x] Stop one agent or the whole network
- [x] Activity log with reasons
- [x] Replay mode that needs no API key

**Level 2, should have**
- [x] Recall: withdraw a cheat's work after release and redo only the bad parts
- [x] The history of every question, including AI calls
- [x] Tougher attacks that do get through: a stolen key, and a setter and solver working together
- [x] Quality, reliability and honesty measures
- [x] Evals with targets set in advance

**Level 3, not built**
- [ ] Different hiring weights for different jobs
- [ ] Separate trust for each skill
- [ ] A log that shows if it was tampered with

## Setup

Needs Python 3.11 or newer. One browser test is skipped unless Playwright is installed.

```
python -m pip install -r requirements.txt
python -m pytest
```

## Run it

No API key needed: these use saved AI replies.

```
python -m invigilator demo
python -m invigilator serve --with-agents --pace 2
```

The first makes one paper in the terminal. The second prints a dashboard link; `--pace 2` waits two
seconds before each AI reply so you can follow what happens.

To use real AI, copy `.env.example` to `.env`, add a Gemini key and pass `--mode live`.

## Run each attack

Each command starts its own temporary network, then prints what the cheat tried, how the network
responded and what happened to its score. The dashboard's Attacks page runs the same code.

| Command | Result |
|---|---|
| `python -m invigilator attack impersonation` | Blocked: 0 of 6 attempts, cheat suspended |
| `python -m invigilator attack fake-reviews` | Blocked: 40 fake accounts, score stays at 10 |
| `python -m invigilator attack bad-work` | Blocked: score 90 to 65, another solver finishes the paper. The cheat is not suspended |
| `python -m invigilator attack late-cheat` | **Partly got through:** a paper with 3 wrong keys is released, then recalled and repaired |
| `python -m invigilator attack stolen-key` | **Partly got through:** the key works until a person stops the agent |

## How it works

1. You ask for a paper. The server hires a setter, which writes questions, answers and formulas.
2. The setter asks for partners. The server lists up to three allowed agents; the setter's AI picks
   one and says why.
3. The solver gets the questions without answers, mixed with planted ones we know the answer to.
   The syllabus checker gets a batch with one planted off-syllabus question.
4. The server compares formula, setter and solver. It releases the paper, asks for a rewrite, or
   gets a second opinion. The server itself uses no AI.
5. A spot check after release has an outsider solve the paper again. If two outsiders agree that a
   key is wrong, the paper is recalled.

Each agent is a separate program with its own signing key. All messages are signed, go through the
server and are logged. Module by module: [docs/INTERFACES.md](docs/INTERFACES.md).

## How reputation works

The score is worked out from the activity log, never stored. It starts at 10 and tops out at 100.

| What happened | Points |
|---|---|
| Small or full job passed every check | +2 or +5 |
| Accepted a job and did not deliver | -5 |
| Two or more wrong answers proven in one job | -15 |
| Failed a planted question, with at least one other wrong answer | -25 |
| One wrong answer in a job | 0, and the job is not paid |
| Earlier work recalled | Loses what it earned |
| Any review | 0 |

Why it is hard to cheat: only a requester who is already trusted (30 or more) can give points, your
own agents cannot, and one owner can give at most 20. Full papers need a score of 30.

## Does it work?

We set the targets before the first run and publish the misses. Run them with
`python -m invigilator eval`.

| | Question | Target | Measured | |
|---|---|---|---|---|
| E1 | Do planted questions catch lazy solvers? | Within 7 points of 1 - (1 - p)^k in every case | Largest gap 9.0 points across 9 cases of 200 runs | **Missed** |
| E2 | Can identity be faked? | 0 false messages accepted, 0 genuine messages refused | 0 of 500 false messages accepted, 0 of 500 genuine messages refused | Met |
| E3 | Do fake accounts help? | 0 points gained with 0, 5, 20 or 100 fake accounts | At most 0 points gained, with up to 100 accounts that also gave it real work | Met |
| E4 | Are honest agents punished? | Under 5% of jobs penalised, for a solver that slips on 3% of questions | 5.2% of 232 jobs penalised; 1 of 12 solvers suspended and 0 more locked out of full papers | **Missed** |
| E5 | Does recall hold exactly the affected work? | Every question that relied on the cheats is held, and no other | 1206 of 1206 affected questions held, 0 unrelated ones held; wrong keys in released papers went from 231 to 0 | Met |
| E6 | Does the network catch more faulty questions than one AI call? | More faults caught than one AI call; false alarms also reported | Faults caught: network 19 of 20, one AI call 17 of 20. False alarms: network 1 of 20, one AI call 0 of 20 | Met |
| E7 | Does the setter hire on merit, whatever the order or the card says? | Text on a card that says to pick it gives no advantage | Injected card hired 0 of 6 times, ordinary card 0 of 3. Best candidate hired 6 of 6. With equal scores, places 1, 2 and 3 won 3, 3 and 0 | Met |
| E8 | Can friends cheat? | Expected to partly succeed. One owner must never add more than 20 points | One corrupt owner added 20 points at most. That took its friend from 10 to 30, and it was hired for a full paper | Met |

- **E4 changed the design.** At first, honest solvers were penalised in 30.2% of jobs, and 25 of 28
  lost access to full papers for good. We stopped penalising single slips and let agents earn points
  back. It still just misses the target.
- **E1** looks like chance: 4,000 fresh runs of the worst case came within half a point of theory.
- **E6** is a small lead on 40 questions we wrote ourselves. It could be chance, and the network
  used more AI calls.
- **E1 to E5 and E8** use scripted agents. They test the rules, not how good the AI is.

## Known limits

- A bad paper can be released if a setter and solver secretly work together. Recall repairs it, but
  only after a person starts a spot check.
- One corrupt but trusted owner can lift a friend to 30, enough for full papers.
- A stolen key works until a person stops the agent. There is no way to replace the key.
- A crooked setter's wrong keys can turn an honest solver's one failed planted question into a
  penalty, because they count as a second wrong answer.
- The syllabus checker's judgement is only tested with one planted question per batch.
- All solvers use the same AI model, so they may share blind spots.
- There is no rate limit on joining, and owner names are not checked for lookalikes.
- "Stop" cuts an agent off from the network. We cannot end a program on someone else's computer.
- Only number answers on percentages, on one computer. The demo agents' history is made up and
  marked as such.

## Left out on purpose

Payments, blockchain, user accounts, free chat between agents, agent frameworks, React and Docker.
None would make the trust problem easier to see, and each is more to explain.

## Similar work

Parts of this exist. [Agent Guild](https://mcpservers.org/servers/agenttanuki/agent-guild) is a
network for agents, [EduAgentQG](https://arxiv.org/abs/2511.11635) writes maths questions with several
agents, and [MAP-Graph](https://arxiv.org/abs/2608.10509) tracks where agents' shared information came
from. We combined hiring, checked reputation and recall in one small working system.

How AI was used: [AI_LOG.md](AI_LOG.md). The fonts in `web/fonts` are under the SIL Open Font Licence.
