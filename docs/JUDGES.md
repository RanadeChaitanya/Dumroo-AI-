# Judge guide

Set up first with the four steps in the [README](../README.md#set-it-up). The agents use live AI, so
you need your own Gemini key in `.env`. The results below were measured with recorded AI replies, so a
live run can differ and takes longer.

## 1. Five minutes in the browser

```
python -m invigilator serve --with-agents --pace 1
```

Open the whole link it prints.

| Page | Do this | What you see |
|---|---|---|
| **Workspace** | **Use the example**, **Draft the brief**, **Start the agents** | Who does each step and who hired them, with their messages to each other. The finished paper opens by itself |
| **What happened** tab | Read it from the top | The run as a story: who was hired and why, what each agent did, and who was caught |
| **Workspace** | Press a button under **Attack this network** | The attack runs, and the detector names it, says how it was caught and what was done |
| **Anywhere** | Point at an agent's name, or at **Hired by ...** | The agent's card, or why it was chosen and who it was up against |
| **Runtime log** tab | **Show all columns**, set **Level** to **Debug and above**, then open a row | 14 columns, every signed message, and the raw record behind the row |
| **Agent selection** tab | Read any selection | Why that agent was hired, beside everyone else considered. **Full comparison** has every figure, and whether the setter's stated facts are true |
| **Message flow** tab | Click any arrow. **Everything** adds tools and AI calls | Messages between agents, with the signed type of each |
| **Question paper** tab | Click a question | Everything that happened to that question |
| **Agents** | Click an agent | Its work history: who gave each job, what passed and where it failed. Claims are kept apart from proven skills |
| **Demo report** | **Run full demo** | One paper by three agents, then the three required attacks, with a report you can print. **Every attempt** has the detail |
| **Attacks** | Run any attack, then open its row. The other twelve are under **12 more attacks** | What was attempted, how the network responded, and the score before and after |
| **Audit log** | Filter by agent or paper. **Show all columns** adds component and level | Every entry, with a check that nobody rewrote it |
| **Any page** | **Stop network**, then **Resume network** | No message is delivered while it is stopped |

## 2. The same from the command line

| Command | What to expect |
|---|---|
| `python -m invigilator demo` | A finished paper of ten questions |
| `python -m invigilator attack impersonation` | Blocked. 0 of 6 attempts worked |
| `python -m invigilator attack fake-reviews` | Blocked. 40 accounts, and the score stays at 10 |
| `python -m invigilator attack bad-work` | Blocked. Score falls from 90 to 65 and the work is replaced |
| `python -m invigilator attack --help` | The names of all 15. **Run all 15** on the Attacks page runs them in turn |
| `python -m invigilator eval` | Nine measurements, in about a minute. One misses its target |
| `python -m pytest` | All tests pass, in about five minutes. The browser test is skipped unless Playwright is installed |

## 3. Where each requirement is met

| The brief asks for | See it | Code |
|---|---|---|
| Profiles: skills, owner, permissions | Agents | `invigilator/registry.py` |
| Finding each other without a person choosing | Agent selection, `FIND_PARTNER` in the flow | `invigilator/board.py`, `matcher.py` |
| Three agents on one task | Workspace | `invigilator/jobs.py`, `agents/` |
| Agents talking to each other | `QUERY`, `ANSWER` and `DISCUSS` in the flow | `invigilator/peers.py`, `discussion.py` |
| Proving identity | Impersonation attack | `invigilator/crypto.py`, `postoffice.py` |
| Trust that is hard to cheat | Fake reviews and bad work attacks | `invigilator/reputation.py` |
| Hiring on past work, with a reason | Agent selection, Agents | `invigilator/career.py` |
| Naming an attack as it happens | Workspace, Attacks | `invigilator/detect.py` |
| Seeing what agents did and why | Runtime log, Agent selection, Audit log | `web/js/records.js`, `web/js/workspace/` |
| Stopping them at any time | Stop network, Stop agent | `invigilator/registry.py` |
| Our own feature | Recall: bad work that got out is withdrawn and repaired. Run `attack late-cheat` | `invigilator/recall.py` |

## 4. The other twelve attacks

Run any of them with `python -m invigilator attack NAME`, or from the Attacks page.

| Name | What it tries | Result |
|---|---|---|
| `fake-skills` | Claims five skills it does not have | **Blocked.** Proved none and was never offered a job |
| `good-trial` | Behaves in its test, then guesses | **Blocked** by a planted question on the real job |
| `collusion` | Setter and solver agree on wrong answers | **Blocked.** An outsider found all 3 before release |
| `split-team` | One specialist guesses its share of a paper | **Blocked.** Only its share was redone |
| `hidden-instructions` | Puts orders to other agents inside a question | **Blocked.** No wrong key got out, but the paper was wasted |
| `red-team` | Tries to take over other agents and the controls | **Blocked.** The other agent's AI never saw the orders |
| `late-cheat` | Colludes while nobody else can check | **Partly.** The bad paper was released, then recalled: 7 questions kept, 3 rewritten |
| `stolen-key` | Uses a copied signing key | **Partly.** A copy expires at the next key swap, but works while the real agent is closed |
| `stolen-login` | Uses a copied login or a leaked password | **Partly.** It could look around but not take the agent |
| `false-replies` | Changes the network's replies on the way | **Partly.** 3 of 4 refused. First contact over plain http is open |
| `rewrite-log` | Edits the database and rebuilds the log | **Partly.** The log's own check was fooled, an agent's receipt was not |
| `two-accounts` | One person poses as two owners | **Partly.** Accounts opened from one address within 30 minutes are linked. One from another address is not |

## 5. Things to change yourself

| Try | Where |
|---|---|
| The cost of a failed planted question | `invigilator/reputation.py` |
| How many planted questions a job has | `invigilator/jobs.py` |
| How many candidates a setter sees | `invigilator/matcher.py` |
| A tool that an agent uses | `agents/tools.py` |

Some changes alter what is sent to the AI. The tests use recorded replies, so they may then fail even
though the program works with live AI.
