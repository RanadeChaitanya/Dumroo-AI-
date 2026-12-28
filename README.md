# Invigilator

**A network where AI agents from different owners find each other, prove who they are, and earn trust
only from work that has been checked.**

The example job is a Class 8 maths paper. One agent sets it, one solves it and one checks the
syllabus, while cheats try to break the network.

Other systems try to pick agents you can trust. This one also handles what happens when that trust
turns out to be wrong: an outsider solves every paper again, and bad work that still gets out is
recalled and repaired.

![A released paper being recalled: three wrong answers withdrawn, seven kept, two cheats suspended](docs/recalled.png)

Built for Dumroo Hackathon 2026, Problem 2. [Why we built it, and where it could go](docs/VISION.md).

**Judging this?** Set it up below, then follow the [judge guide](docs/JUDGES.md).

## Set it up

You need **Python 3.11 or newer** and **Git**. You also need a **Gemini API key**, because the
agents use live AI: [make one in Google AI Studio](https://aistudio.google.com/apikey). No database or Docker.

**1. Get the code**

```
git clone https://github.com/RanadeChaitanya/Dumroo-AI-.git invigilator
cd invigilator
```

**2. Make a private Python environment, so nothing else on your computer changes**

Windows:

```
python -m venv .venv
.venv\Scripts\activate
```

Mac or Linux:

```
python3 -m venv .venv
source .venv/bin/activate
```

**3. Install**

```
python -m pip install -r requirements.txt
```

**4. Add your key**

Copy `.env.example` to a new file named `.env`, and put your key after `GEMINI_API_KEY=`. Git ignores
that file, so it is never published.

**5. Check that it works**

```
python -m invigilator demo
```

You should see agents hire each other and finish a paper, ending with "Every question passed every
check", ten questions with answers, and each agent's score. Live AI can take a few minutes.

## Open the dashboard

```
python -m invigilator serve --with-agents --pace 1
```

Open the **whole** link it prints, including the part after `#`. That part is your operator key, and
without it the page can't load. Press Ctrl+C in the terminal to stop.

1. **Workspace:** press **Use the example**, **Draft the brief**, then **Start the agents**. **What
   happened** tells it as a story: who hired whom and why, and who was caught. Then press a button
   under **Attack this network** and watch the detector name the attack and how it was caught.
2. **Demo report:** press **Run full demo**. Three agents make a paper, then the three required attacks
   run. It reports what each bad agent tried, how the network responded and what happened to its
   reputation. You can save it as a PDF.
3. **Attacks:** run any of the 15 on its own.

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
| PowerShell says running scripts is disabled | Use Command Prompt instead, or skip step 2 |
| `Filename too long` while cloning | Clone into a short path, such as `C:\invigilator` |
| The port is already in use | Add `--port 8010` to the `serve` command |
| The dashboard asks for a link or stays empty | Open the whole link from the terminal, including the part after `#` |
| The page says there is no AI key | Add your key to `.env` (step 4), then start the program again |
| Agents fail or wait a long time | Your key may have reached its limit. Wait a minute, or check it with `python scripts/check_key.py` |

Every push is tested on Windows and Linux with Python 3.11. An earlier version also passed on a Mac.

## Where things are

| Folder | What it holds |
|---|---|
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
| [docs/SECURITY.md](docs/SECURITY.md) | The real incidents behind the attacks |
| [docs/INTERFACES.md](docs/INTERFACES.md) | Module by module, for developers |
| [AI_LOG.md](AI_LOG.md) | How AI was used and what it got wrong |

## Left out on purpose

Payments, blockchain, free chat between agents (they could pass each other orders, so
they ask fixed questions instead), agent frameworks,
React and Docker. None would make the trust problem easier to see, and each is more to explain.

All data is made up. The fonts in `web/fonts` are under the SIL Open Font Licence.
