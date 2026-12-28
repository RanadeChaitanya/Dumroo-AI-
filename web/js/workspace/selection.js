import { badge, bar, el, facts, fold, listed, plural, role, table } from "../dom.js";
import { agentLink } from "../hover.js";
import { partOf } from "../records.js";

// Why each agent was chosen: everyone the network looked at, what it measured, and what decided it.
const right = (c) => Object.values(c.skills).reduce((sum, s) => sum + s.right, 0);
const asked = (c) => Object.values(c.skills).reduce((sum, s) => sum + s.asked, 0);
const MEASURES = {
  fit: ["fit for this job", (c) => c.record?.fit ?? null],
  score: ["score", (c) => c.proven.score], jobs_passed: ["jobs passed", (c) => c.proven.jobs_passed],
  jobs_failed: ["jobs failed", (c) => c.proven.jobs_failed, true], planted_passed: ["planted questions correct", (c) => c.proven.planted_passed],
  test_questions_right: ["test questions correct", right], seconds: ["seconds per question", (c) => c.seconds, true],
};
const PURPOSE = { spot: "Independent verifier", confirm: "Second independent verifier" };
const shown = (value) => value === null || value === undefined ? "not measured" : String(value);

// Every difference between the agent that lost and the one that won, from the same recorded figures.
function against(loser, winner) {
  const ahead = [], behind = [];
  for (const [name, read, lower] of Object.values(MEASURES)) {
    const its = read(loser), best = read(winner);
    if (its === null || best === null || its === best) continue;
    ((its > best) !== Boolean(lower) ? ahead : behind).push(`${name} (${its} against ${best})`);
  }
  return [behind.length ? `Behind on ${listed(behind)}.` : "Behind on nothing measured.", ahead.length ? `Ahead on ${listed(ahead)}.` : ""].join(" ").trim();
}

const rank = (c) => c.record?.fit ?? c.proven.score;
// The parts of its past that count for this job
function past({ record: r }) {
  if (!r) return null;
  const lines = [r.asked ? `${r.right} of ${r.asked} right on this work` : "No past jobs on this work",
    r.planted_asked ? `${r.planted_right} of ${r.planted_asked} hidden tests passed` : "",
    r.last_trouble ? `Last mistake ${r.jobs_since ? `${plural(r.jobs_since, "job")} ago` : "on its latest job"}: ${r.last_trouble.charAt(0).toLowerCase()}${r.last_trouble.slice(1)}` : r.jobs ? `No mistakes in ${plural(r.jobs, "job")}` : ""];
  return el("ul", { class: "past" }, lines.filter(Boolean).map((line) => el("li", {}, line)));
}

const inOrder = ({ agent_id: id, data }) => {
  const winner = data.candidates.find((c) => c.agent_id === id);
  return [winner, ...data.candidates.filter((c) => c !== winner).sort((a, b) => rank(b) - rank(a))];
};

function verdict({ by, grounds = [] }, names) {
  if (by === "human") return el("p", { class: "verdict" }, "Chosen by the network, by fixed rule");
  const held = grounds.filter((g) => g.holds).length;
  return el("p", { class: "verdict" }, `Chosen by ${names[by] ?? "the setter"}`, grounds.length
    ? badge(held === grounds.length ? "off" : "part", held === grounds.length ? "Best on every measure it named" : `Best on ${held} of the ${plural(grounds.length, "measure")} it named`) : "");
}

// What pointing at a hire shows
export function preview(event, { names }) {
  if (!event?.data.candidates) return null;
  const list = inOrder(event);
  return [el("header", {}, el("div", {}, el("h3", {}, `Why ${list[0].name}?`), el("p", {}, title(event)))),
    el("p", { class: "because" }, readable(event.reason)),
    el("ul", { class: "ranks" }, list.map((c, i) => el("li", { class: i ? "" : "won" }, el("span", {}, c.name), bar(rank(c), i ? "off" : ""), el("strong", {}, String(rank(c)))))),
    verdict(event.data, names)];
}

function leads(winner, all) {
  const best = Object.values(MEASURES).filter(([, read, lower]) => read(winner) !== null && all.every((c) => c === winner
    || (read(c) !== null && read(c) !== read(winner) && (read(winner) > read(c)) !== Boolean(lower))));
  return best.length ? `Best of all on ${listed(best.map(([name, read]) => `${name} (${read(winner)})`))}.` : "Not the best of all on any one measure.";
}
// An AI sometimes quotes the field names it was given
const readable = (reason) => reason.replace(/\b(jobs_passed|jobs_failed|planted_passed|test_questions_right)\b/g, (code) => MEASURES[code][0]);

export const title = ({ data }) => (PURPOSE[data.purpose] ?? role(data.role)) + partOf(data);

function decision(event, names, paper) {
  const { by, candidates, ruled_out: out = [], grounds = [], purpose, same_model: same = [] } = event.data;
  const own = by === "human"; // the network chose, not a setter
  const winner = candidates.find((c) => c.agent_id === event.agent_id);
  const list = inOrder(event);
  const failed = grounds.filter((g) => !g.holds);
  const row = (c, state, why) => [c.name, state, ...(c.proven ? [String(c.proven.score), String(c.proven.jobs_passed), String(c.proven.jobs_failed),
    c.proven.planted_total ? `${c.proven.planted_passed} of ${c.proven.planted_total}` : "none yet", `${right(c)} of ${asked(c)}`, shown(c.seconds)] : ["", "", "", "", "", ""]), why];
  const card = (c) => el("li", { class: c === winner ? "won" : "" },
    el("div", {}, agentLink(c.agent_id, names, c.name), c === winner ? badge("ok", "Hired") : ""),
    el("div", { class: "rating" }, el("strong", {}, String(rank(c))), bar(rank(c), c === winner ? "" : "off")), past(c),
    same.includes(c.agent_id) && c !== winner ? el("p", {}, "Same AI model as the solver") : null);
  return el("article", { class: "selection", id: `sel-${event.seq}` },
    el("header", {}, el("h3", {}, title(event)), verdict(event.data, names)),
    el("p", { class: "reason" }, readable(event.reason)),
    el("ul", { class: "cards" }, list.map(card)),
    out.length ? el("p", { class: "hint" }, `Not eligible: ${listed(out.map((c) => `${c.name} (${c.why.charAt(0).toLowerCase()}${c.why.slice(1)})`))}.`) : null,
    fold(`sel-${event.seq}`, "Full comparison",
    facts([
      ["Decided by", own ? "The network, by fixed rule" : `${names[by] ?? "The setter"}, ${candidates.length === 1 ? "with one eligible agent"
        : grounds.length ? "using its AI model, because the records were close" : "on their work histories"}`],
      ["Pool", `${plural(candidates.length + out.length, "agent")} considered, ${candidates.length} eligible, 1 selected`],
      ["Rule", !own ? "" : purpose ? "Owner uninvolved in this paper, then a different AI model if possible, then the best work history" : "Best work history for this job: questions right on these skills, recent jobs, hidden tests and delivery"],
      ["Entry checks", `Online and free, a different owner, covers Class ${paper.school_class}, skills proven by audition`],
      ["Stated claims", own || !grounds.length ? "" : el("ul", { class: "claims" }, grounds.map((g) => el("li", {},
        badge(g.holds ? "ok" : "part", g.holds ? "Confirmed" : "Not supported"),
        ` ${g.versus === "better" ? "Best" : "Equal best"} on ${MEASURES[g.measure][0]}: ${shown(g.its)}, others' best ${shown(g.next_best)}`)))]]),
    failed.length && !own ? el("p", { class: "hint" }, "The setter may choose anyone on the shortlist. The network records when its reasoning does not match the figures.") : null,
    table(["Agent", "Outcome", "Score", "Jobs passed", "Jobs failed", "Planted", "Skill tests", "Sec / question", "Reason"], [
      ...list.map((c) => c === winner ? row(c, badge("ok", "Selected"), candidates.length === 1 ? "The only eligible agent." : leads(winner, candidates))
        : row(c, badge("off", "Not selected"), `${same.includes(c.agent_id) ? "Claims the same AI model as the solver. " : ""}${against(c, winner)}`)),
      ...out.map((c) => row(c, badge("off", "Not eligible"), `${c.why}.`))])));
}

export const decisions = (events) => events.filter((e) => e.action === "hired" && e.data.candidates?.some((c) => c.agent_id === e.agent_id));

export const show = (events, { names, paper }) => {
  const found = decisions(events);
  return found.length ? found.map((e) => decision(e, names, paper)) : el("p", { class: "empty" }, "No agent has been selected yet.");
};
