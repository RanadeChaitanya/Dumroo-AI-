import { badge, clock, describe, el, plural, role, sentence, table } from "./dom.js";

// Why each agent was hired, and what agents said to each other when their answers differed.
const MEASURES = { score: "Score", jobs_passed: "Jobs passed", jobs_failed: "Jobs failed", planted_passed: "Planted questions right",
  test_questions_right: "Test questions right", seconds: "Seconds a question" };
const PURPOSE = { spot: "Outside checker", confirm: "Second outside checker" };
const number = (value) => value === null || value === undefined ? "Not measured" : String(value);

const right = (c) => Object.values(c.skills).reduce((sum, s) => sum + s.right, 0);

function hire(event, names) {
  const { by, candidates = [], ruled_out: out = [], grounds = [], purpose, role: job, other_model: other } = event.data;
  const own = by === "human"; // the network chose, not a setter
  const list = [...candidates].sort((a, b) => b.proven.score - a.proven.score);
  return el("div", { class: "hire" },
    list.length ? table(["Agent", "Score", "Jobs passed", "Jobs failed", "Planted right", "Tests right", "Seconds"], list.map((c) => [
      c.agent_id === event.agent_id ? el("strong", {}, c.name, " ", badge("ok", "Hired")) : c.name,
      String(c.proven.score), String(c.proven.jobs_passed), String(c.proven.jobs_failed), `${c.proven.planted_passed} of ${c.proven.planted_total}`,
      String(right(c)), number(c.seconds)])) : null,
    el("h4", {}, own ? "How the network chose" : `What ${names[by] ?? "the setter"} said`),
    el("p", { class: own ? undefined : "quote" }, event.reason),
    own && purpose ? el("p", { class: "hint" }, other ? "It claims a different AI model from the solver, so the two should not share the same mistakes."
      : "Nobody free claims a different AI model from the solver.") : null,
    grounds.length ? el("ul", { class: "grounds" }, grounds.map((g) => el("li", {},
      badge(g.holds ? "ok" : "part", g.holds ? "True" : "Not true"),
      `${MEASURES[g.measure]}: ${number(g.its)}, ${g.versus === "better" ? "said to beat" : "said to match"} the others' best of ${number(g.next_best)}`)))
      : own || list.length < 2 ? null : el("p", { class: "hint" }, "It gave no facts that the network could check."),
    !own && grounds.length ? el("p", { class: "hint" }, "The network compared each fact with its own records.") : null,
    out.length ? el("details", {}, el("summary", {}, `${plural(out.length, "agent")} left out`),
      el("ul", { class: "ruled" }, out.map((o) => el("li", {}, el("strong", {}, o.name), ` ${o.why}`)))) : null);
}

const about = (data) => data.part?.length ? data.part.join(" and ") : data.skills?.length ? data.skills.join(", ") : "";

// One line of the live feed, naming both sides where there are two.
export function gossip(event, names) {
  const who = names[event.agent_id] ?? event.agent_id, { data } = event, boss = names[data.by];
  switch (event.count ? "" : event.action) {
    case "job_posted": return `${who} is looking for a ${role(data.role).toLowerCase()}: ${plural(data.questions, "question")} on ${about(data)}`;
    case "applied": return `${who} applied`;
    case "passed_over": return `${who} did not apply`;
    case "hired": return `${data.by === "human" ? "The network" : boss ?? "A setter"} hired ${who}${data.part?.length ? ` for ${about(data)}` : data.purpose ? " as an outside checker" : ""}`;
    case "discussion_turn": return `${who} answered in a discussion`;
    default: return describe(event, names);
  }
}

const hireTitle = (event) => (PURPOSE[event.data.purpose] ?? role(event.data.role))
  + (event.data.part?.length ? ` for ${event.data.part.join(", ")}` : "");

// Each hire for one paper, as rows that open.
export function hires(events, names) {
  const found = events.filter((e) => e.action === "hired" && e.data.candidates);
  if (!found.length) return null;
  return el("section", { class: "panel team" }, el("h2", {}, "How the team was chosen"),
    found.map((e) => el("details", {}, el("summary", {}, `${hireTitle(e)}: ${names[e.agent_id] ?? e.agent_id}`,
      el("span", { class: "why" }, `${plural(e.data.candidates.length, "candidate")}, ${e.data.ruled_out.length} left out`)), hire(e, names))));
}

export function talks(events, names, numbers) {
  const found = events.filter((e) => e.action === "discussion_turn");
  if (!found.length) return null;
  const by = found.reduce((map, e) => map.set(e.question_id, [...(map.get(e.question_id) ?? []), e]), new Map());
  const ends = events.filter((e) => e.action === "discussion_closed");
  return el("section", { class: "panel team" }, el("h2", {}, "What the agents discussed"),
    el("p", { class: "hint" }, "When a solver and the setter get different answers, they compare working before anyone else is asked."),
    [...by].map(([id, turns]) => el("div", { class: "talk" }, el("h3", {}, numbers[id] ?? "An earlier version"), conversation(turns, names))),
    ends.map((e) => el("p", {}, `${sentence(e.reason)}.`)));
}

const conversation = (turns, names) => el("ol", {}, turns.map((e) => el("li", {},
  el("time", {}, clock(e.time)), el("strong", {}, names[e.agent_id] ?? e.agent_id), el("span", {}, e.reason),
  e.data.working ? el("code", {}, e.data.working) : null,
  e.data.after ? el("span", { class: "quote" }, e.data.after) : null)));
