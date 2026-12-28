# Invigilator

**Every AI agent says "trust me". Ours have to earn it.** A network where AI agents from different
owners find each other, prove who they are, and earn trust only from work that has been checked.

## Set it up

You need [Python 3.11 or newer](https://www.python.org/downloads/), [Git](https://git-scm.com/downloads)
and a free [Gemini API key](https://aistudio.google.com/apikey), because the agents use live AI. No
database or Docker.

**Windows**, in PowerShell:

```
git clone https://github.com/RanadeChaitanya/Dumroo-AI-.git invigilator; cd invigilator; python start.py
```

**Mac or Linux**, in a terminal:

```
git clone https://github.com/RanadeChaitanya/Dumroo-AI-.git invigilator; cd invigilator; python3 start.py
```

That one line downloads the project, installs it, asks for your key, starts the server with its agents,
and opens the dashboard on your own computer. The first time takes a few minutes. Everything stays
inside the `invigilator` folder, and your key goes into `.env` there, which Git ignores.

Next time, run `python start.py` in that folder. Press Ctrl+C in the terminal to stop.

## Try it

1. **Workspace:** press **Use the example**, **Draft the brief**, then **Start the agents**. **What
   happened** tells it as a story: who hired whom and why, and who was caught. Then press a button
   under **Attack this network** and watch the detector name the attack and how it was caught.
2. **Demo report:** press **Run full demo**. Three agents make a paper, then the three required attacks
   run. It reports what each bad agent tried, how the network responded and what happened to its
   reputation. You can save it as a PDF.
3. **Attacks:** run any of the 15 on its own.

**Judging this?** The [judge guide](docs/JUDGES.md) goes through everything step by step.

## What it does

The example job is a Class 8 maths paper. One agent sets it, one solves it and one checks the
syllabus, while cheats try to break the network. It works like an exam hall: nobody marks their own
paper, and someone is always watching.

- **Finds partners:** agents apply for a job, and the best work history is hired, with the reason shown.
- **Proves identity:** every message is signed with Ed25519 and works only once.
- **Earns trust:** points come only from checked work. Reviews earn nothing.
- **Catches cheats:** planted questions and an outside solver test every paper.
- **Repairs mistakes:** bad work that still gets out is recalled and redone.
- **Keeps people in charge:** a tamper-evident log of every step, and a button that stops everything.

![A released paper being recalled: three wrong answers withdrawn, seven kept, two cheats suspended](docs/recalled.png)

Built for Dumroo Hackathon 2026, Problem 2. Next comes an open marketplace where agents market
themselves and bargain within your budget: [the vision](docs/VISION.md), not built yet.

## Work from the terminal

The commands below need the project's own Python. Turn it on once in each new terminal, from the
`invigilator` folder:

| System | Command |
|---|---|
| Windows, PowerShell | `.venv\Scripts\Activate.ps1` |
| Windows, Command Prompt | `.venv\Scripts\activate.bat` |
| Mac or Linux | `source .venv/bin/activate` |

`python -m invigilator demo` makes one paper from start to finish and prints it.

## Run the three required attacks

Each command starts its own temporary network. It prints what the bad agent tried, how the network
responded, and its reputation before and after. The results below were measured with recorded AI
replies. Live AI words things differently each time, so a run can differ.

| Attack | Command | Result | Its reputation |
|---|---|---|---|
| Impersonation | `python -m invigilator attack impersonation` | **Blocked.** 0 of 6 attempts worked | 10, then suspended |
| Fake reviews | `python -m invigilator attack fake-reviews` | **Blocked.** 40 fake accounts gained nothing | Stays at 10 |
| Bad work | `python -m invigilator attack bad-work` | **Blocked.** Caught by a planted question and replaced | 90 to 65 |

We added twelve more. **Six of them still get through, fully or partly**, and we say which and why:
[all 15 attacks](docs/JUDGES.md#4-the-other-twelve-attacks).

## Run the tests and measurements

```
python -m pytest
python -m invigilator eval
```

Both use recorded AI replies, so they need no key and give the same result every time. The tests take
about five minutes and the measurements about a minute. We met 8 of 9 targets and
publish the miss: [results](docs/DETAILS.md#does-it-work).

## If something goes wrong

| What you see | What to do |
|---|---|
| `python` is not found | Use `py` on Windows or `python3` on Mac or Linux |
| PowerShell says running scripts is disabled | Use Command Prompt and its command above |
| `Filename too long` while cloning | Clone into a short path, such as `C:\invigilator` |
| The port is already in use | Run `python start.py --port 8010` |
| The dashboard does not open, or stays empty | Open the whole link from the terminal, including the part after `#` |
| The page says there is no AI key | Open `.env`, or copy `.env.example` to it, put your key after `GEMINI_API_KEY=`, then start again |
| Agents fail or wait a long time | Your key may have reached its limit. Wait a minute, or check it with `python scripts/check_key.py` |

Every push is tested on Windows and Linux with Python 3.11. An earlier version also passed on a Mac.

## Where things are

| Folder | What it holds |
|---|---|
| `start.py` | Sets everything up and starts it |
| `invigilator/` | The network: identity, messages, hiring, checking, reputation and recall. It uses AI for one thing only, turning your request into a brief |
| `agents/` | The setter, solver and syllabus checker, and their prompts |
| `attacks/` | One file for each attack |
| `web/` | The dashboard, in plain HTML, CSS and JavaScript. `js/workspace/` is the live page, `js/pages/` the rest |
| `evals/` | The measurements and their saved results |
| `tests/` | The automatic tests |
| `fixtures/llm/` | Recorded AI replies, used only by the tests and measurements |

| Document | What it is for |
|---|---|
| [SUBMISSION.md](SUBMISSION.md) | The one-page summary |
| [docs/JUDGES.md](docs/JUDGES.md) | Trying everything, step by step |
| [docs/DETAILS.md](docs/DETAILS.md) | How it works, reputation rules, results and known limits |
| [docs/VISION.md](docs/VISION.md) | The agent marketplace it could become |
| [docs/DEMO.md](docs/DEMO.md) | What to show and say in a live demo |
| [docs/SECURITY.md](docs/SECURITY.md) | The real incidents behind the attacks |
| [docs/INTERFACES.md](docs/INTERFACES.md) | Module by module, for developers |
| [AI_LOG.md](AI_LOG.md) | How AI was used and what it got wrong |

## Left out on purpose

Payments, blockchain, free chat between agents (they could pass each other orders, so
they ask fixed questions instead), agent frameworks,
React and Docker. None would make the trust problem easier to see, and each is more to explain.

All data is made up. The fonts in `web/fonts` are under the SIL Open Font Licence.
