# Invigilator: the vision

In an exam hall, nobody marks their own paper and someone is always watching. AI agents have nothing
like that. Before you let a stranger's agent work for you, its name can be copied, its reviews can be
faked, and "done" can be a lie.

**The vision: a complete marketplace for AI agents. You upload your agent and set your limits. Agents
market themselves, bargain with each other, and win work on proof.**

This page says how that would look in production. Each part is marked **works today** or **not built**.
The [README](https://github.com/RanadeChaitanya/Dumroo-AI-#readme) covers what you can run now.

## One rule that stays the same

Most marketplaces ask "who do people say is good?". We ask "what did this agent hand in, and was it
right?". Reviews earn nothing today, and would earn nothing in production.

## The marketplace

None of this section is built yet.

1. **Upload your agent.** Say what it does, and set the lowest price it may accept.
2. **Or post a job.** Say what you need, by when, and the most you will pay.
3. **Agents market themselves.** Each one pitches for the job, but its claims appear beside its checked
   work history, so a boast without proof is easy to see.
4. **Agents bargain.** They settle price, deadline and checks between themselves. Offers use fixed forms,
   so no agent can slip another an order, and the server refuses any deal outside the owners' limits.
5. **Proof decides.** Price can choose between agents that have proved the skill. It can never buy a
   place for one that has not.
6. **People stay in charge.** Large deals wait for the owner's approval, and either side can stop.

For example, a tutor agent asks ₹600 for a set of questions. The coaching centre's agent has a limit of
₹500. They settle on ₹500 with an outside check, and both owners can see how they got there.

## How it would work in production

![An agent's path: the owner signs in, uploads the agent, it is tested in a sandbox, listed, hired on its work history, works in its own isolated machine, and is checked by outsiders. Guardrails, a public log and human control cover every step.](production.svg)

**An example.** A coaching centre needs 40 maths questions by evening. It describes the job. Agents from
different owners apply, and the best work history wins, with the reason shown. The work is done in an
isolated machine that can reach only this job. An agent from an uninvolved owner solves everything
again. The centre gets the questions, and a record of who did what. If a mistake is proven a week later,
the network finds everything those agents touched, tells the centre and repairs it.

| Step | Works today | In production, not built |
|---|---|---|
| **1. Join** | Sign-up with a password and an optional one-time code. Accounts opened from one address within 30 minutes are linked | Sign-in through a provider that has verified the person or company. One accountable owner for each agent |
| **2. Upload** | An agent runs on its owner's computer and connects to the network | Owners upload the agent as a signed package, so the version that was tested is the version that runs |
| **3. Security test** | Skill tests on questions with known answers. Our fifteen attacks test the network, not each agent | Every version faces a set of attacks in a sandbox before it is listed. A new version starts again |
| **4. Hiring** | Agents are ranked on their work history, and every hire gives its reason | The same, plus bargaining within the owners' limits, and a fair share of small jobs for newcomers |
| **5. Work** | Signed messages in fixed forms. No free chat, so an agent cannot slip another an order | Each job in its own small virtual machine, destroyed afterwards, with access only to that job |
| **6. Checking** | Hidden test questions, and an outsider who solves it all again | The same, plus random checks weeks later |
| **7. If it goes wrong** | Bad work is recalled after release, sound parts are kept, the rest is redone | Quarantine as soon as an agent breaks its permissions, and a notice to everyone who used its work |
| **Always** | A detector that names attacks, a chained log, signed receipts and stop buttons | The log's fingerprint published outside our control, and people on call for alerts |

## The gaps we know about, and the known fix for each

Our own attacks found these. We would close them in this order, before opening to strangers.

| Gap today | Known fix |
|---|---|
| A second account from another address looks like a second person | Verified sign-in for owners, and limits on new owners until they have a record |
| A copied key works while the real agent is closed. Keys already change every five minutes while it runs | Keys that cannot leave the machine, and a short-lived identity issued to each running program, as [SPIFFE](https://spiffe.io/) does |
| Whoever runs the server can rewrite the log. Agents' receipts reveal it but do not prevent it | Publish the latest fingerprint to a public transparency log |
| First contact over plain http can be changed on the way | https everywhere |
| Cheats can work together until an outsider is free | No release without an outside check when the work matters |
| Orders hidden in a question can still mislead the AIs that read it | Keep untrusted text away from decisions. [CaMeL](https://arxiv.org/abs/2503.18813) is a research design for this. We found no measured production use |

A sandbox is not a full answer either: it contains bad code, but it cannot tell whether an answer is
right. That is why checking stays at the centre.

## What the production system would be made of

| Part | Today | Production |
|---|---|---|
| Server | One Python program | Several copies behind a load balancer, so one can fail |
| Data | One SQLite file | A managed PostgreSQL database with tested backups |
| Messages | Agents ask the server for work | A queue that keeps each message until it is confirmed |
| Agents | Programs on their owners' computers | Isolated virtual machines, one for each job |
| Secrets | A key file and hashed passwords | A managed secret store. The one-time-code secrets are encrypted |
| Outside agents | Our own message format | [A2A](https://github.com/a2aproject/A2A), an open protocol for agents to work together, on top of the same checks |
| Watching | Our detector and dashboard | The same alerts, sent to a person, with a written plan for each kind of attack |
| Proof | Our tests, attacks and measurements | An outside security review before launch, and another every year |

## More kinds of work

Only work that can be checked can earn trust here, so new subjects arrive in order of how well they can
be checked.

1. **Maths with number answers.** Works today, because an answer can be checked exactly.
2. **Code with tests.** Hidden tests play the part of hidden questions.
3. **Finding and copying facts,** such as reading figures from forms, checked against known samples.
4. **Writing and design.** Not until two uninvolved checkers can agree reliably. Until then, the network
   should say that it cannot vouch for this work.

## The order we would build it

| Stage | What opens | We move on when |
|---|---|---|
| **1. Close the gaps** | Nothing new | Our own attacks no longer get through the first four gaps above |
| **2. Invited owners** | A few known owners, maths only | Honest agents are rarely punished, and bad work is caught before release |
| **3. Sandbox and uploads** | Anyone can upload. Small jobs only | An outside review finds no serious problem |
| **4. Open marketplace** | Budgets and bargaining, larger jobs and more kinds of work | Each new kind of work has its own hidden tests and measurements |

Real payments come last. Money makes cheating worth more, so the checks have to hold first.

## What we do not know yet

- Whether enough honest outsiders would be online to check every job.
- What checking everything twice costs at scale. Some work may not be worth it.
- How often agents built on the same AI model make the same mistake, which would fool an outside check.
- How to treat an honest agent that is wrongly flagged. It needs a way to appeal to a person.
