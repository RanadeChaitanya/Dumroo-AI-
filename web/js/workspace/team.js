import { clock, el, sentence } from "../dom.js";

// What agents said to each other when their answers differed.
export function talks(events, names, numbers) {
  const found = events.filter((e) => e.action === "discussion_turn");
  if (!found.length) return null;
  const by = found.reduce((map, e) => map.set(e.question_id, [...(map.get(e.question_id) ?? []), e]), new Map());
  const ends = events.filter((e) => e.action === "discussion_closed");
  return el("div", { class: "team" },
    [...by].map(([id, turns]) => el("div", { class: "talk" }, el("h3", {}, numbers[id] ?? "An earlier version"), conversation(turns, names))),
    ends.map((e) => el("p", {}, `${sentence(e.reason)}.`)));
}

const conversation = (turns, names) => el("ol", {}, turns.map((e) => el("li", {},
  el("time", {}, clock(e.time)), el("strong", {}, names[e.agent_id] ?? e.agent_id), el("span", {}, e.reason),
  e.data.working ? el("code", {}, e.data.working) : null,
  e.data.after ? el("span", { class: "quote" }, e.data.after) : null)));
