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
| Four agents of our own are enough | Chaitanya wanted others to bring agents and compete on equal terms, and asked for more built-in ones | Eight built-in agents and any brought by others, under the same rules. Every second small paper goes to a newcomer |
| Send every disagreement straight to a second solver | Chaitanya asked for agents that solve by discussing, like a shared workspace for agents | The setter and solver exchange their sums first. If a solver gives in, an outsider must solve the paper |
| Show the reason a setter gives for hiring | One said neither solver had failed a job, but MathSolver had | The setter names the facts it used and the server checks each one. In eval E7, 26 of 27 were true |
| A failed job removes an agent's skills, so it must audition again | A cheat that behaves in auditions won them straight back. Found by reading the log of our own attack | The failure uses up one of the owner's three tries, and the owner must ask for the next test |
| Tell agents that a question is data, not an order | Of four wrong keys with hidden orders, three got past every check except the last, and one got into the paper | Code refuses a question that states its own answer, and an outsider solves the paper before release. No wrong key gets out now, though the paper is wasted |
| Look up an owner's failed tries whenever a skill is checked | The fake accounts eval no longer finished in two minutes | Only the events that matter are read. A 20-account run went from 9.4 to 1.2 seconds |
| Sign what agents send, and rely on that | Chaitanya asked how secure the communication between agents really is. An agent could not tell a real order from one changed on the way | The network signs its replies too, and an attack shows both what this stops and what it does not |
| A login with only a password of 8 characters | Chaitanya asked for much stronger logins. In the Snowflake case, a stolen password was enough | One-time codes, 15 characters, limits on guesses that survive a restart, and the password again before risky steps |
| Stop an agent when its key is used by a second program | The thief could still read one inbox first | A second program now waits until the first is quiet, so it reads nothing while the real agent runs |
| Report the new stolen key attack as "blocked" | The thief was only refused because the test agent had an unanswered job. A patient one would get in | The wait covers only jobs being worked on, and the attack shows the thief getting in |
| The setter picks from everyone who is able | Chaitanya asked for agents that act more on their own | Openings go on a board and each agent decides whether to apply |
| The new login card, after its tests had passed | It showed the word "null" where a panel was empty. Found by looking at a screenshot | Fixed, with a check in the browser test |
| Pass on an agent's reason when it turns a question down | We attacked our own network with harmless orders. The setter's AI obeyed the polite one each time | The words stay in the log for people and never reach another agent's AI. Orders obeyed in eval E9: 4 of 20 before, 0 of 20 now |
| Split a paper among specialists | It could leave no outsider free to check it, and one agent could take two parts | Solvers check each other's parts, and an agent gets a second part only if nobody else can do it |
| Eval E4 was up to date | The README still showed a run from before a rule change. Found by running it again | The newer, slightly worse result is published: 1 of 12 honest solvers suspended |
| A dashboard that explains itself in sentences | Chaitanya found it wordy, badly laid out and informal, with a weak log | Shorter formal wording, and a live view of every message, tool and AI call |
| Agents that meet only through the server's shared state | Chaitanya: that is closer to shared memory than communication, and the agents have too few tools | Partners query the setter directly, and each agent has its own tools |
| A live view with a four-column log | Chaitanya found it unprofessional, and wanted each current action logged and the reason for every choice of agent | A runtime log with 14 columns and work in progress, and a selection record that explains the winner and every agent that lost |
| The example works without a key | Only the first run did. On the second, scores had changed, no reply was saved, and honest agents were marked as failing. Found by reading the new log | Replies saved for three runs in a row, with a test |
| Replies saved for three runs in a row are enough | After an attack the example failed again: the batches were new, so honest agents were marked as failing | Replay now joins saved replies question by question, and still refuses if any question is new. It claims no time or tokens for a joined reply |
| The tests pass on my computer, so they pass on Windows | The first run on GitHub failed there. Every save waited for a slow disk and all requests queued behind it. Copied by adding a slow disk here | The database no longer waits for the disk on each save |
| A log with every column always shown | Chaitanya found it hard to read | Five columns in plain words, with all 14 one click away, and cards that appear on pointing at an agent or a hire |
| A second run of the bad work attack was "blocked" | The cheat was never hired, so nothing was tested. Found by a second AI asked to criticise the screens | It now makes room for the cheat, and says "not tested" if it still never works |
| Every figure on the first screen | Chaitanya called it AI slop. A second AI reviewed each screen and most of its cuts were taken | One main thing on each screen, one sentence for each part of an attack, and the figures behind a click |
| The write-up fits on one page | Printed on A4, it ran onto a second | Trimmed, and measured again |
| A list of tools stored under the name `tools` | It hid the module of the same name, so one solver crashed. Found by a test | Renamed |
| The setter's AI picks a partner from scores | Chaitanya: the reasons were thin, and an agent needs a real history | Each agent has a work history, and every hire gives a reason taken from it |
| Saved AI replies, so judges need no key | Chaitanya did not want saved replies | The agents use live AI. Recorded replies are only for tests and measurements |
| A workspace built from logs and charts | Chaitanya: "I can just see logs everywhere" | The run is told as a story, and attacks can be started and seen caught on the same page |
| A copied signing key works until its owner replaces it | Chaitanya asked for a realistic fix | Agents swap keys every five minutes, and using an old one raises an alert |
| Two accounts by one person cannot be caught | Partly wrong: sign-ups from one address can be linked | Linked accounts count as one owner. A second address still gets through |
