import { api } from "./api.js";
import { clock, el, describe, plural, render, role, standing, table } from "./dom.js";

const PERMISSIONS = {
  write_questions: "Write questions",
  find_partners: "Find and hire partners",
  read_questions: "Read questions, without the answer key",
  submit_answers: "Hand in answers",
  submit_syllabus_review: "Hand in a syllabus review",
};

let list, card, ask, history = null, wanted = "", problem = "";

export function setup(section, openDialog) {
  ask = openDialog;
  list = el("div", { class: "roll" });
  card = el("div", { class: "card" });
  section.append(el("h1", {}, "Agents"), el("div", { class: "split" }, list, card));
}

export function show(state, id) {
  const agent = state.agents.find((a) => a.agent_id === id) ?? state.agents[0];
  render(list, [state.agents, agent?.agent_id], () => state.agents.length
    ? el("ul", {}, state.agents.map((a) => el("li", {},
      el("a", { id: `roll-${a.agent_id}`, href: `#agents/${encodeURIComponent(a.agent_id)}`,
        "aria-current": a === agent ? "true" : undefined },
      el("span", {}, a.claim.name), el("span", { class: "score" }, el("span", { class: "sr" }, "Score "), String(a.proven.score)),
      el("span", { class: "state" }, `${role(a.claim.role)}, ${standing(a).toLowerCase()}`)))))
    : el("p", { class: "empty" }, "No agents have joined yet."));
  if (!agent) return card.replaceChildren();
  // Reload the history whenever this agent or its record changes.
  const key = JSON.stringify([agent.agent_id, agent.proven, agent.status]);
  if (key !== wanted) load(key, agent.agent_id, state);
  render(card, [agent, history, problem], () => cardFor(agent, state.names));
}

async function load(key, id, state) {
  wanted = key;
  history = null;
  problem = "";
  try {
    const reply = await api.agent(id);
    if (wanted === key) history = reply.history;
  } catch (error) {
    if (wanted === key) problem = error.message;
  }
  if (wanted === key) show(state, id);
}

const pairs = (rows) => el("dl", { class: "facts" },
  rows.filter(([, value]) => value).flatMap(([name, value]) => [el("dt", {}, name), el("dd", {}, value)]));

function cardFor(agent, names) {
  const { claim, proven } = agent;
  const allowed = new Set(agent.permissions);
  const act = agent.status === "active" ? "stop" : "resume";
  const verb = act === "stop" ? "Stop" : "Resume";
  return [
    el("div", { class: "head" },
      el("div", {}, el("h2", {}, claim.name),
        el("p", {}, `${role(claim.role)} owned by ${agent.owner}. ${standing(agent)}.`)),
      agent.status === "suspended"
        ? el("p", { class: "why" }, "Suspended by the network for cheating. The reason is in its score history or the day book.")
        : el("button", { id: "agent-act", class: act === "stop" ? "stop" : undefined, type: "button",
          onclick: () => ask({
            title: `${verb} ${claim.name}?`,
            help: act === "stop"
              ? "The network will refuse its messages and give its work to another agent. The program itself keeps running on its owner's computer."
              : "The network will accept its messages and offer it work again.",
            go: `${verb} agent`, path: `/api/agents/${encodeURIComponent(agent.agent_id)}/${act}` }) },
        `${verb} agent`)),
    el("div", { class: "two" },
      el("section", { class: "claimed" }, el("h3", {}, "What its owner claims"),
        el("p", { class: "hint" }, "Written by the owner. Nobody has checked it."),
        el("p", { class: "quote" }, claim.description || "No description."),
        pairs([["Skills", claim.skills.join(", ")], ["Classes", claim.classes.join(", ")],
          ["Best for", claim.best_for], ["Not for", claim.not_for], ["AI model", claim.model]])),
      el("section", { class: "proven" }, el("h3", {}, "What the network has proven"),
        el("p", { class: "hint" }, proven.from_seed ? "From checked work. Includes made-up sample history." : "From checked work only."),
        pairs([["Score", `${proven.score} out of 100`],
          ["Work", `${plural(proven.jobs_passed, "job")} passed, ${proven.jobs_failed} failed`],
          ["Planted questions", proven.planted_total ? `${proven.planted_passed} of ${proven.planted_total} correct` : "None given yet"],
          ["Quality", `${proven.quality}%`], ["Reliability", `${proven.reliability}%`], ["Honesty", `${proven.honesty}%`]]),
        proven.jobs_passed + proven.jobs_failed < 5
          ? el("p", { class: "hint" }, "With little work behind them, the percentages start near 50.") : null)),
    el("section", {}, el("h3", {}, "What the network lets it do"),
      el("ul", { class: "rules" }, Object.entries(PERMISSIONS).map(([code, text]) =>
        el("li", { class: allowed.has(code) ? "yes" : "no" },
          el("strong", {}, allowed.has(code) ? "Allowed" : "Refused"), text)))),
    el("section", {}, el("h3", {}, "How its score changed"), scoreHistory(names)),
  ];
}

function scoreHistory(names) {
  if (problem) return el("p", { class: "error" }, problem);
  if (!history) return el("p", { class: "empty" }, "Loading.");
  const changes = history.filter((h) => h.change);
  if (!changes.length) return el("p", { class: "empty" }, "No checked work yet, so it has the starting score.");
  return table(["Time", "What happened", "Change", "Score"], changes.toReversed().map(({ event, change, score }) => [
    clock(event.time),
    el("span", {}, describe(event, names), event.reason ? el("span", { class: "why" }, event.reason) : null,
      event.origin === "seed" ? el("span", { class: "tag" }, "Sample history") : null),
    el("span", { class: change < 0 ? "loss" : undefined }, change > 0 ? `+${change}` : String(change)),
    String(score)]));
}

