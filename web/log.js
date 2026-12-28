import { api } from "./api.js";
import { BAD, badge, clock, describe, el, EVENTS, facts, ledger, plural, render, role, sentence, toggler, words } from "./dom.js";

// The audit log: every event and AI call, newest first.
const HEADINGS = [{ text: "Event" }, { text: "Agent" }, { text: "Detail", minor: true }, { text: "Score" }, { text: "Time" }];
const KINDS = {
  hiring: ["Discovery and hiring", ["paper_requested", "job_posted", "applied", "passed_over", "shortlisted", "hired", "job_accepted", "job_declined"]],
  talk: ["Agent to agent", ["query_sent", "query_answered", "discussion_opened", "discussion_turn", "discussion_closed"]],
  tools: ["Agent steps", ["agent_step"]],
  checks: ["Results and checks", ["audition_started", "audition_marked", "result_received", "question_approved", "question_rejected", "question_held", "question_reinstated", "question_replaced", "planted_passed", "planted_failed", "spot_check", "job_passed", "work_wrong", "job_abandoned", "work_recalled", "paper_released", "paper_failed", "paper_recalled"]],
  identity: ["Identity and messages", ["joined", "join_refused", "message_accepted", "message_blocked", "review_received", "agent_suspended", "owner_joined", "owner_signed_in", "login_refused", "login_changed", "key_replaced", "log_mismatch"]],
  people: ["Operator actions", ["agent_stopped", "agent_resumed", "agent_suspended", "network_stopped", "network_resumed"]],
  ai: ["Model calls", []],
};
const ROUTINE = new Set(["message_accepted", "job_accepted"]);
const PAGE = 100;

let box, controls, health, state, rows = [], lastEvent = 0, lastCall = 0, loading = false, problem = "", limit = PAGE;
const filter = { search: "", agent: "", paper: "", kind: "", result: "", routine: false };
const open = new Set();
const toggle = toggler(open, draw);

export function setup(section) {
  controls = el("form", { class: "filters", role: "search", "aria-label": "Filter the log", onsubmit: (e) => e.preventDefault() });
  health = el("div", { class: "health" });
  box = el("div", {});
  section.append(el("div", { class: "pagehead" }, el("div", {}, el("h1", {}, "Audit log"),
    el("p", {}, "Append-only and hash-chained.")),
  el("div", { class: "actions" }, el("button", { id: "log-save", type: "button", class: "plain", onclick: download }, "Export JSONL"))),
  health, controls, box);
}

export function show(next, id, entered) {
  state = next;
  if (entered && id) focusOn(Number(id));
  if (entered) check();
  if (entered || (state.events.at(-1)?.seq ?? 0) > lastEvent) load();
  draw();
}

// Arriving from a link elsewhere: clear the filters, so the entry cannot be hidden.
function focusOn(seq) {
  Object.assign(filter, { search: "", agent: "", paper: "", kind: "", result: "", routine: true });
  open.clear();
  open.add(`e${seq}`);
  target = `e${seq}`;
}
let target = "";

async function load() {
  if (loading) return;
  loading = true;
  try {
    const { events, ai_calls: calls } = await api.log(lastEvent, lastCall);
    rows = rows.concat(
      events.filter(({ event }) => event.seq > lastEvent).map(({ event, change, score, hash }) => ({ id: `e${event.seq}`, time: event.time, event, change, score, hash })),
      calls.filter((call) => call.id > lastCall).map((call) => ({ id: `a${call.id}`, time: call.time, call })),
    ).sort((a, b) => b.time - a.time || (b.event?.seq ?? 0) - (a.event?.seq ?? 0));
    lastEvent = Math.max(lastEvent, ...events.map((e) => e.event.seq));
    lastCall = Math.max(lastCall, ...calls.map((c) => c.id));
    problem = "";
  } catch (error) {
    problem = error.message;
  }
  loading = false;
  draw();
}

async function check() {
  let found;
  try {
    found = await api.logCheck();
  } catch (error) {
    return render(health, error.message, () => el("p", { class: "error" }, error.message));
  }
  const holders = Object.values(found.holders);
  const against = holders.filter((h) => !h.fits).length;
  render(health, found, () => [
    found.first_bad || against ? badge("bad", "Integrity failed") : badge("ok", "Integrity verified"),
    el("p", {}, found.first_bad ? `Entry ${found.first_bad} was changed or removed after it was written.`
      : against ? `${plural(against, "agent")} ${against === 1 ? "holds a signed receipt" : "hold signed receipts"} that this log contradicts.`
      : `${plural(found.events, "entry").replace("entrys", "entries")}, hash chain intact.`),
    el("button", { id: "log-check", type: "button", class: "quiet", onclick: check }, "Recheck"),
    el("p", { class: "hint" }, holders.length && !against
      ? `${plural(holders.length, "agent")} ${holders.length === 1 ? "holds" : "hold"} matching signed receipts.`
      : holders.length ? "" : "No agent holds a receipt yet, so a complete rewrite would go unnoticed.")]);
}

const what = (row) => row.call ? `${state.names[row.call.agent_id] ?? row.call.agent_id} ${row.call.mode === "scripted" ? "followed a script, no AI" : "asked the AI"}`
  : describe(row.event, state.names);
const label = ({ call, event }) => call ? (call.mode === "scripted" ? "Script run" : "Model call")
  : event.action === "agent_step" ? `${event.data.kind === "model" ? "Model step" : "Tool"}: ${event.data.name}`
  : EVENTS[event.action] ?? sentence(words(event.action));
const why = (row) => row.call ? row.call.error || (row.call.mode === "scripted" ? "" : `${row.call.model}, ${(row.call.latency_ms / 1000).toFixed(1)} seconds, ${row.call.tokens_in + row.call.tokens_out} tokens`)
  : row.event.reason;
const isBad = (row) => row.call ? Boolean(row.call.error) : BAD.has(row.event.action);
// AI calls are saved without a paper, but every job's ID starts with its paper's
const paperOf = (row) => row.event ? row.event.paper_id : state.papers.find((p) => row.call.job_id.startsWith(`${p.paper_id}-`))?.paper_id;

function matches(row) {
  const { event, call } = row;
  if (!filter.routine && event && (ROUTINE.has(event.action) || event.origin === "seed")) return false;
  if (filter.agent && (event ?? call).agent_id !== filter.agent) return false;
  if (filter.paper && paperOf(row) !== filter.paper) return false;
  if (filter.kind && !(call ? filter.kind === "ai" : KINDS[filter.kind][1].includes(event.action))) return false;
  if (filter.result === "bad" && !isBad(row)) return false;
  if (filter.result === "points" && !row.change) return false;
  const text = filter.search.trim().toLowerCase();
  return !text || `${what(row)} ${why(row)} ${JSON.stringify(event ?? call)}`.toLowerCase().includes(text);
}

function set(change) {
  Object.assign(filter, change);
  limit = PAGE;
  draw();
}

function choice(name, label, all, options) {
  return el("label", {}, el("span", {}, label), el("select", { id: `log-${name}`, onchange: (e) => set({ [name]: e.target.value }) },
    el("option", { value: "" }, all), options.map(([value, text]) => el("option", { value, selected: filter[name] === value }, text))));
}

function draw() {
  if (!state) return;
  const { search, ...rest } = filter; // typing must not rebuild the box being typed in
  render(controls, [rest, search && document.activeElement?.id === "log-search" ? "" : search, state.agents.map((a) => a.agent_id), state.papers.map((p) => p.paper_id)], () => [
    el("label", { class: "wide" }, el("span", {}, "Search"), el("input", { id: "log-search", type: "search", value: filter.search, oninput: (e) => set({ search: e.target.value }) })),
    choice("agent", "Agent", "All agents", state.agents.map((a) => [a.agent_id, a.claim.name])),
    choice("paper", "Paper", "All papers", state.papers.map((p, i) => [p.paper_id, `Paper ${state.papers.length - i}, ${clock(p.created)}`])),
    choice("kind", "Type", "All types", Object.entries(KINDS).map(([key, [text]]) => [key, text])),
    choice("result", "Result", "Any result", [["bad", "Problems only"], ["points", "Changed a score"]]),
    el("label", { class: "check" }, el("input", { id: "log-routine", type: "checkbox", checked: filter.routine, onchange: (e) => set({ routine: e.target.checked }) }), "Routine entries and sample history")]);
  const found = rows.filter(matches);
  const at = target ? found.findIndex((r) => r.id === target) : -1;
  if (at >= limit) limit = at + PAGE;
  render(box, [found.length, found[0]?.id, found.at(-1)?.id, rows.length, limit, problem, [...open], state.names, filter], () => [
    problem ? el("p", { class: "error", role: "alert" }, problem) : "",
    el("p", { class: "tally" }, `Showing ${Math.min(limit, found.length)} of ${rows.length} entries`),
    found.length ? ledger("Audit log", HEADINGS, found.slice(0, limit).map(line), open, toggle)
      : el("p", { class: "empty" }, rows.length ? "Nothing matches these filters." : "Nothing has happened yet."),
    found.length > limit ? el("button", { id: "log-more", type: "button", class: "plain", onclick: () => { limit += PAGE; draw(); } }, "Show 100 more") : ""]);
  if (at >= 0) {
    const row = document.getElementById(`row-${target}`);
    target = "";
    row.focus({ preventScroll: true });
    row.scrollIntoView({ block: "center" });
  }
}

const line = (row) => ({
  id: row.id,
  tone: isBad(row) ? "bad" : row.call ? "ai" : "",
  cells: [label(row), state.names[(row.event ?? row.call).agent_id] ?? "Coordinator", why(row), row.change ? el("span", { class: `points ${row.change < 0 ? "loss" : ""}` }, row.change > 0 ? `+${row.change}` : String(row.change)) : "",
    el("time", { datetime: new Date(row.time).toISOString() }, clock(row.time))],
  detail: () => detail(row),
});

const exact = (ms) => `${new Date(ms).toLocaleString("en-IN", { hour12: false })}.${String(ms % 1000).padStart(3, "0")}`;

function detail(row) {
  const { event, call } = row;
  const { agent_id: agent, job_id: job, question_id: question } = event ?? call;
  const previous = event && rows.find((r) => r.event?.seq === event.seq - 1);
  const about = facts([
    ["Entry", event ? `${event.seq}, ${words(event.action)}` : `AI call ${call.id}`], ["Exact time", exact(row.time)],
    ["Agent", agent && el("a", { href: `#agents/${encodeURIComponent(agent)}` }, state.names[agent] ?? agent)], ["Agent ID", agent],
    ["Reason", event?.reason], ["Paper", paperOf(row)], ["Job", job], ["Question", question],
    ["Score", row.change ? `${row.score - row.change} to ${row.score}` : ""],
    ["Source", event?.origin === "seed" ? "Made-up sample history" : ""]]);
  const more = event ? Object.entries(event.data).map(([key, value]) => [sentence(words(key)), value_(value)])
    : [["Mode", { live: "Live", record: "Recorded", replay: "Saved reply, original figures" }[call.mode] ?? sentence(call.mode)], ["Model", call.model], ["Prompt", call.prompt_version],
      ["Time taken", `${call.latency_ms} ms`], ["Tokens in", String(call.tokens_in)], ["Tokens out", String(call.tokens_out)], ["Error", call.error]];
  const link = event ? facts([["This entry's link", row.hash], ["Built on", previous?.hash ?? "Nothing, this is the first entry"]]) : null;
  const only = (id, text) => id ? el("button", { type: "button", class: "plain", onclick: () => set({ search: id, agent: "", paper: "", kind: "", result: "", routine: true }) }, text) : null;
  return el("div", { class: "result" },
    el("div", { class: "two" }, about, more.length ? el("div", {}, el("h3", {}, event ? "Payload" : "As reported by the agent"), facts(more)) : null),
    link ? el("details", { class: "links" }, el("summary", {}, "Hash chain"), el("p", { class: "hint" }, "Each link is made from this entry and the link before it, so changing any entry breaks every later link."), link) : null,
    el("div", { class: "actions" }, only(job, "Show this whole job"), only(question, "Show this question")));
}

function value_(value) {
  if (Array.isArray(value)) return value.map((v) => v?.name ? `${v.name} (${v.score})` : value_(v)).join(", ") || "None";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  // Audition results: skill, then right and asked
  if (value && typeof value === "object" && Object.values(value).every((v) => Array.isArray(v) && v.length === 2)) {
    return Object.entries(value).map(([skill, [right, asked]]) => `${skill} ${right} of ${asked}`).join(", ");
  }
  if (value && typeof value === "object") return JSON.stringify(value);
  return state.names[value] ?? (["setter", "solver", "syllabus"].includes(value) ? role(value) : String(value));
}

// One JSON object per line. Not CSV: agents choose some of this text, and a spreadsheet would run a formula hidden in it.
function download() {
  const text = rows.filter(matches).map((r) => JSON.stringify(r.call ? { type: "ai_call", ...r.call } : { type: "event", ...r.event, change: r.change, score: r.score, hash: r.hash })).join("\n");
  const url = URL.createObjectURL(new Blob([`${text}\n`], { type: "application/x-ndjson" }));
  el("a", { href: url, download: "invigilator-log.jsonl" }).click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
