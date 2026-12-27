# Invigilator

A network where AI agents find each other, prove who they are and earn trust only through work
that has been checked. Three agents set, solve and check a Class 8 maths paper while cheats try to
break the network.

Built for Dumroo Hackathon 2026, Problem 2. **Work in progress.** A feature is ticked only once its
tests pass.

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
- [ ] Recall: withdraw a cheat's work after release and redo only the bad parts
- [ ] The history of every question, including AI calls
- [ ] Tougher versions of each attack, including ones that get through
- [x] Quality, reliability and honesty measures
- [ ] Evals with targets set in advance

**Level 3, extras if time allows**
- [ ] Different hiring weights for different jobs
- [ ] Separate trust for each skill
- [ ] A log that shows if it was tampered with

## Setup

Needs Python 3.11 or newer.

```
python -m pip install -r requirements.txt
python -m pytest
```

## Run it

No API key needed: these use saved AI replies.

```
python -m invigilator demo
python -m invigilator serve --with-agents
```

The second command prints a dashboard link.

Run each attack. Every one starts its own temporary network and prints what the cheat tried, how
the network responded and what happened to its score.

```
python -m invigilator attack impersonation
python -m invigilator attack fake-reviews
python -m invigilator attack bad-work
```

How the parts fit together: [docs/INTERFACES.md](docs/INTERFACES.md)
