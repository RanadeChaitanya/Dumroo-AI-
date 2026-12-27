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
