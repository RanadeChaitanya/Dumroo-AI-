import { el, facts, ledger, listed, plural, render, role, toggler } from "./dom.js";
import { COMPONENTS, LEVELS, NETWORK, shortJob, span, stamp } from "./records.js";

// The runtime log of one paper, oldest first, and what every agent is doing at this moment.
const HEADINGS = ["Seq", "Timestamp", "Elapsed", "Level", "Component", "Operation", "Agent", "Target", "Job", "Item", "Status", "Duration", "Tokens", "Message"]
  .map((text) => ({ text, class: `c-${text.toLowerCase()}` }));
const filter = { level: "INFO", component: "", agent: "", search: "" };
const open = new Set();
let follow = true, latest, rows = [];
const toggle = toggler(open, () => draw());
const parts = {};

export const nameOf = (id, names) => !id ? "" : id === NETWORK || id === "human" ? "coordinator" : names[id] ?? id;

export function setup(box) {
  parts.bar = el("form", { class: "logbar", role: "search", "aria-label": "Filter the runtime log", onsubmit: (e) => e.preventDefault() });
  parts.body = el("div", { class: "logbody" });
  box.append(parts.bar, parts.body);
}

const set = (change) => { Object.assign(filter, change); draw(); };
const pick = (name, text, options) => el("label", {}, el("span", {}, text), el("select", { id: `rt-${name}`, onchange: (e) => set({ [name]: e.target.value }) },
  options.map(([value, label]) => el("option", { value, selected: filter[name] === value }, label))));

export function show(state, found) {
  latest = state;
  rows = found;
  draw();
}

function matches(row) {
  if (LEVELS.indexOf(row.level) < LEVELS.indexOf(filter.level)) return false;
  if (filter.component && row.component !== filter.component) return false;
  if (filter.agent && row.agent !== filter.agent && row.target !== filter.agent) return false;
  const text = filter.search.trim().toLowerCase();
  return !text || cells(row).slice(0, 13).concat(row.message).join(" ").toLowerCase().includes(text);
}

function draw() {
  const { names, paper } = latest;
  const team = [...new Set(rows.flatMap((r) => [r.agent, r.target]))].filter((id) => id && id !== NETWORK && id !== "human");
  const shown = rows.filter(matches);
  const { search, ...rest } = filter; // typing must not rebuild the box being typed in
  render(parts.bar, [rest, team, follow], () => [
    pick("level", "Level", [["DEBUG", "Debug and above"], ["INFO", "Info and above"], ["WARN", "Warnings and errors"], ["ERROR", "Errors only"]]),
    pick("component", "Component", [["", "All"], ...COMPONENTS.map((c) => [c, c])]),
    pick("agent", "Agent", [["", "All"], ...team.map((id) => [id, nameOf(id, names)])]),
    el("label", { class: "wide" }, el("span", {}, "Search"), el("input", { id: "rt-search", type: "search", value: search, oninput: (e) => set({ search: e.target.value }) })),
    el("label", { class: "check" }, el("input", { id: "rt-follow", type: "checkbox", checked: follow, onchange: (e) => { follow = e.target.checked; draw(); } }), "Follow"),
    el("p", { class: "count", id: "rt-count" })]);
  const debug = rows.filter((r) => r.level === "DEBUG").length;
  document.getElementById("rt-count").textContent = `${shown.length} of ${plural(rows.length, "record")}${filter.level !== "DEBUG" && debug ? `, ${debug} debug hidden` : ""}`;
  const before = parts.body.firstElementChild, at = before && [before.scrollTop, before.scrollLeft];
  const changed = render(parts.body, [paper.paper_id, shown.map((r) => [r.seq, r.status, r.tokens]), [...open], names], () => shown.length
    ? ledger("Runtime log", HEADINGS, shown.map((row) => ({ id: `rt${row.seq}`, tone: `${row.level.toLowerCase()}${row.running ? " running" : ""}`, cells: cells(row), detail: () => detail(row) })), open, toggle)
    : el("p", { class: "empty" }, rows.length ? "No records match these filters." : "Waiting for the first record."));
  const table = parts.body.firstElementChild;
  if (changed && at) [table.scrollTop, table.scrollLeft] = at;
  if (changed && follow && !open.size) table.scrollTop = table.scrollHeight;
  tick(parts.body, latest.now);
}

// Rows still running count up without the table being rebuilt
export const tick = (box, now) => { for (const node of box.querySelectorAll("[data-since]")) node.textContent = span(now - Number(node.dataset.since)); };
const since = (row) => el("span", { "data-since": String(row.time) });

function item(row) {
  const { question } = row;
  return question ? latest.names[question]?.replace("Question ", "Q") ?? "earlier" : "";
}

const cells = (row) => [String(row.seq), stamp(row.time), `+${((row.time - latest.paper.created) / 1000).toFixed(3)}`, row.level, row.component, row.operation,
  nameOf(row.agent, latest.names), nameOf(row.target, latest.names), shortJob(row.job, latest.paper.paper_id), item(row), row.status,
  row.running ? since(row) : row.duration === null ? "" : span(row.duration), row.tokens === null ? "" : row.tokens.toLocaleString("en-IN"), row.message];

export function detail(row, names = latest.names) {
  const { event, call } = row, { data } = event;
  return el("div", { class: "result" }, el("p", {}, row.message),
    el("div", { class: "two" }, facts([
      ["Agent", nameOf(row.agent, names)], ["Target", nameOf(row.target, names)], ["Job", row.job], ["Item ID", row.question],
      ["Model", row.model], ["Prompt", call?.prompt_version], ["Tokens in", call && String(call.tokens_in)], ["Tokens out", call && String(call.tokens_out)],
      ["Model time", call && (call.mode === "replay" && !call.latency_ms && !call.error ? "Joined from saved replies to the same questions" : `${call.latency_ms} ms${call.mode === "replay" ? " when first recorded, replayed here" : ""}`)],
      ["Skills", data.skills?.join?.(", ")], ["Audit entry", el("a", { href: `#log/${row.seq}` }, String(row.seq))]]),
    el("details", { open: true }, el("summary", {}, "Raw record"), el("pre", {}, JSON.stringify({ ...event, ...(call ? { ai_call: call } : {}) }, null, 2)))),
    row.component.startsWith("agent.") ? el("p", { class: "hint" }, "Reported by the agent itself. Durations are measured by the server.") : null);
}

// One cell for each agent on this paper: its current action, or its last one.
export function current(box, state, found) {
  const { names, agents } = state;
  const team = [...new Set(found.filter((r) => r.event.action === "hired").map((r) => r.target))];
  const doing = team.map((id) => {
    const agent = agents.find((a) => a.agent_id === id);
    const mine = found.filter((r) => r.agent === id && r.level !== "DEBUG" && r.operation !== "partner.apply");
    return { id, agent, now: mine.findLast((r) => r.running && r.component !== "matcher") ?? mine.findLast((r) => r.running), last: mine.at(-1) };
  });
  render(box, [doing.map(({ id, agent, now, last }) => [id, agent?.status, agent?.working, now?.seq, last?.seq]), names], () => !doing.length
    ? el("p", { class: "empty" }, "No agent has been selected yet.")
    : el("ul", {}, doing.map(({ id, agent, now, last }) => {
      const out = agent && agent.status !== "active";
      return el("li", { class: out ? "bad" : now ? "on" : "" }, el("a", { href: `#agents/${encodeURIComponent(id)}` }, nameOf(id, names)),
        el("span", {}, role(agent?.claim.role)), el("strong", {}, out ? agent.status : now?.operation ?? (agent?.working ? "working" : "idle")),
        now ? since(now) : el("span", {}, last ? `last: ${last.operation}` : ""));
    })));
  tick(box, state.now);
}

export const summary = (found) => {
  const calls = found.filter((r) => r.component === "agent.model");
  return listed([plural(found.filter((r) => r.event.action === "message_accepted").length, "signed message"), plural(calls.length, "model call"),
    plural(found.filter((r) => r.component === "agent.tool").length, "tool call"), `${calls.reduce((sum, r) => sum + (r.tokens ?? 0), 0).toLocaleString("en-IN")} tokens`]);
};
