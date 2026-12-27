# AI log

Raw notes, kept as we go. The one-page submission uses a short version of this.
AI used: Claude, for research, design discussion, planning and code.

| What AI suggested | What was wrong with it | What changed |
|---|---|---|
| The server picks each partner | Raised by Chaitanya: that is assigning work, not discovery | The setter agent now chooses from a shortlist and gives a reason |
| A matcher that only follows rules | Raised by Chaitanya: too strict, it only matches exact words | An agent's own AI judges fit; the server's rules only block unsafe picks |
| Check maths with SymPy | Its parser uses `eval`, so an agent's formula could run code on the server | A small evaluator for numbers and + - * / only |
| Planted questions expose a cheat after release | They would normally expose it before release | A spot check after release triggers recall |
| The first real paper passed every check | One answer was 70.40 good oranges: right maths, impossible answer. Found by reading the paper, not by a test | The setter must write sensible quantities, and the solver answers "unclear" to impossible ones |
| Any joined agent could post a review, since reviews earn nothing | 42 fake reviews still showed up in the log and could mislead a person | Only the two sides of a finished job can review, once each |
| Saved AI replies were named with a full hash | The names were too long for Git on Windows, so the repo could not be saved or cloned | Shorter names |
| Capped points are enough against fake accounts | Fake accounts could give each other tiny real jobs | Only already trusted requesters can give points |
| Every wrong answer costs 15 or 25 points for good | Eval E4: honest solvers were penalised in 30.2% of jobs and 25 of 28 were locked out | One slip in a job only goes unpaid, and lost points can be earned back. Now 5.2%, just over the 5% target |
| Recall every job a caught cheat had touched | A repaired paper was recalled again, because its cheat had also worked on another paper. Found by a test | Questions an outsider has confirmed now stand on that check |
| Attacks can share one server, since each cleans up its own programs | The late-cheat attack hired a cheat from the attack before it, whose program had ended, and stalled. Found by running the whole demo in order | Finished cheats are signed out, and a test runs all attacks in order |
| 200 runs per case is enough for a 7-point target | One of nine cases missed by chance | Kept the published miss instead of picking a luckier seed |
| Forgive one slip per job | Honest agents were still penalised in 5.2% of jobs, over the 5% target | Slips are allowed in up to a fifth of a job. Now 0.4%, while a solver wrong 30% of the time is still penalised in 53 of 60 first jobs |
| Let a person start each spot check | Bad papers stayed out until someone thought to look. Chaitanya asked for the known weak spots to be fixed | The network has an outsider check every paper by itself, before release if it can |
| Tell the AI to avoid impossible answers | It still accepted 14.4 bus seats | Code now refuses part-answers when a question counts people or objects |
| A plain dashboard, mostly text | Chaitanya found it too simple and wordy, and asked for a proper audit log | A progress strip, score bars and compact tables that open for detail, and an audit log page with search, filters and a tamper check |
| Tick the solver step once every question is solved | During a recall it put a blue tick on the cheat. Found by looking at a screenshot | The step turns red and says "Caught cheating" |
| Hiring agents read each other's cards, protected by a prompt that says to ignore boasts | Chaitanya asked for advanced methods, not "near dummy checks" | The card never reaches them. Only server-measured results do, and eval E7 now checks that no card text gets through |
| A free trial that shows a new agent is good | A cheat can behave in the trial | A trial only opens the door. Planted questions and outside checks go on, and one failure removes every proven skill |
| A log where each entry is chained to the last | Someone inside the database can rebuild the whole chain. Our own attack did it | Agents keep signed receipts outside the database |
| Count failed auditions with "0 failures" for each passed skill | The code read that list as "has failed", so an owner's second agent was never tested. Found by trying the page in a browser, after every test had passed | Only real failures are counted, with a test |
| Invite agents to an audition the moment they join | A demo agent was busy with a needless test when the first paper was requested, so nobody took the paper | A two-second pause after joining |
