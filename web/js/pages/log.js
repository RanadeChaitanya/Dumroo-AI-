import { api } from "../api.js";
import { badge, clock, el, facts, ledger, plural, render, role, sentence, toggler, words } from "../dom.js";
import { COMPONENTS, LEVELS, records, shortJob, span, stamp } from "../records.js";
import { fold, nameOf, simple, switcher, view } from "../workspace/runtime.js";

// The audit log: every record of every paper, newest first, with its score change and its link in the hash chain.
const HEADINGS = ["Seq", "Timestamp", "Level", "Component", "Operation", "Agent", "Target", "Job", "Status", "Duration", "Tokens", "Score", "Hash", "Message"]
  .map((text) => ({ text, class: `c-${text.toLowerCase()}` }));
const SIMPLE = ["Time", "Agent", "What happened", "Result", "Score"].map((text) => ({ text, class: `s-${text.split(" ")[0].toLowerCase()}` }));
const PAGE = 100;

let box, controls, health, state, rows = [], entries = [], calls = [], lastEvent = 0, lastCall = 0, loading = false, problem = "", limit = PAGE;
const filter = { search: "", agent: "", paper: "", component: "", level: "INFO", result: "", sample: false };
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
  Object.assign(filter, { search: "", agent: "", paper: "", component: "", level: "", result: "", sample: true });
  open.clear();
  open.add(`e${seq}`);
  target = `e${seq}`;
}
let target = "";

async function load() {
  if (loading) return;
  loading = true;
  try {
    const next = await api.log(lastEvent, lastCall);
    entries = entries.concat(next.events.filter(({ event }) => event.seq > lastEvent));
    calls = calls.concat(next.ai_calls.filter((call) => call.id > lastCall));
    lastEvent = Math.max(lastEvent, ...entries.slice(-1).map((e) => e.event.seq));
    lastCall = Math.max(lastCall, ...calls.slice(-1).map((c) => c.id));
    const found = records(entries.map((e) => e.event), { calls }), used = new Set(found.map((r) => r.call));
    rows = found.map((row, i) => ({ ...row, change: entries[i].change, score: entries[i].score, hash: entries[i].hash })).concat(
      calls.filter((call) => !used.has(call)).map(reported)).sort((a, b) => b.time - a.time || b.seq - a.seq);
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

// A model call that came without a step of its own, as from an agent somebody else wrote
const reported = (call) => ({ id: `a${call.id}`, seq: 0, time: call.time, call, component: "agent.model", operation: call.mode === "scripted" ? "script.run" : "model.report",
  agent: call.agent_id, target: "", job: call.job_id, question: "", status: call.error ? "failed" : "ok", level: call.error ? "ERROR" : "INFO", duration: null,
  tokens: call.tokens_in + call.tokens_out, model: call.model, message: call.error || (call.mode === "scripted" ? "Followed a script, no AI used" : `Reported a call to ${call.model}`) });
// AI calls are saved without a paper, but every job's ID starts with its paper's
const paperOf = (row) => row.event ? row.event.paper_id : state.papers.find((p) => row.job.startsWith(`${p.paper_id}-`))?.paper_id ?? "";

function matches(row) {
  if (!filter.sample && row.event?.origin === "seed") return false;
  if (LEVELS.indexOf(row.level) < LEVELS.indexOf(filter.level)) return false;
  if (filter.agent && row.agent !== filter.agent && row.target !== filter.agent) return false;
  if (filter.paper && paperOf(row) !== filter.paper) return false;
  if (filter.component && row.component !== filter.component) return false;
  if (filter.result === "points" && !row.change) return false;
  const text = filter.search.trim().toLowerCase();
  return !text || `${row.component} ${row.operation} ${row.status} ${row.message} ${nameOf(row.agent, state.names)} ${nameOf(row.target, state.names)} ${JSON.stringify(row.event ?? row.call)}`.toLowerCase().includes(text);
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
  render(controls, [rest, view, search && document.activeElement?.id === "log-search" ? "" : search, state.agents.map((a) => a.agent_id), state.papers.map((p) => p.paper_id)], () => [
    el("label", { class: "wide" }, el("span", {}, "Search"), el("input", { id: "log-search", type: "search", value: filter.search, oninput: (e) => set({ search: e.target.value }) })),
    choice("agent", "Agent", "All agents", state.agents.map((a) => [a.agent_id, a.claim.name])),
    choice("paper", "Paper", "All papers", state.papers.map((p, i) => [p.paper_id, `Paper ${state.papers.length - i}, ${clock(p.created)}`])),
    view.full ? choice("component", "Component", "All components", COMPONENTS.map((c) => [c, c])) : "",
    choice("level", "Level", "Debug and above", [["INFO", "Info and above"], ["WARN", "Warnings and errors"], ["ERROR", "Errors only"]]),
    choice("result", "Score", "Any", [["points", "Changed a score"]]),
    el("label", { class: "check" }, el("input", { id: "log-sample", type: "checkbox", checked: filter.sample, onchange: (e) => set({ sample: e.target.checked }) }), "Sample history"),
    switcher("log-columns", () => set({ component: "" }))]);
  // A link to one entry clears the level, and that entry must keep a line of its own
  const all = rows.filter(matches), found = view.full || !filter.level ? all : fold(all);
  const at = target ? found.findIndex((r) => r.id === target) : -1;
  if (at >= limit) limit = at + PAGE;
  box.classList.toggle("simple", !view.full);
  render(box, [view, found.length, found[0]?.id, found.at(-1)?.id, rows.length, limit, problem, [...open], state.names, filter], () => [
    problem ? el("p", { class: "error", role: "alert" }, problem) : "",
    el("p", { class: "tally" }, `${all.length} of ${rows.length} entries${found.length < all.length ? ", with repeats on one line" : ""}`),
    found.length ? ledger("Audit log", view.full ? HEADINGS : SIMPLE, found.slice(0, limit).map(line), open, toggle)
      : el("p", { class: "empty" }, rows.length ? "Nothing matches these filters." : "Nothing has happened yet."),
    found.length > limit ? el("button", { id: "log-more", type: "button", class: "plain", onclick: () => { limit += PAGE; draw(); } }, "Show 100 more") : ""]);
  if (at >= 0) {
    const row = document.getElementById(`row-${target}`);
    target = "";
    row.focus({ preventScroll: true });
    row.scrollIntoView({ block: "center" });
  }
}

const points = ({ change }) => change ? el("span", { class: `points ${change < 0 ? "loss" : ""}` }, change > 0 ? `+${change}` : String(change)) : "";
const line = (row) => ({
  id: row.id,
  tone: row.level.toLowerCase(),
  cells: !view.full ? [...simple(row, state.names), points(row)] : [row.seq ? String(row.seq) : "", el("time", { datetime: new Date(row.time).toISOString() }, `${day(row.time)}${stamp(row.time)}`), row.level, row.component, row.operation,
    nameOf(row.agent, state.names), nameOf(row.target, state.names), shortJob(row.job, ""), row.status, row.duration === null ? "" : span(row.duration),
    row.tokens === null ? "" : row.tokens.toLocaleString("en-IN"), points(row), row.hash?.slice(0, 8) ?? "", row.message],
  detail: () => row.group ? el("ul", { class: "bullets" }, row.group.map((r) => el("li", {}, el("a", { href: `#log/${r.seq}` }, r.message)))) : detail(row),
});

const day = (ms) => new Date(ms).toDateString() === new Date().toDateString() ? "" : `${new Date(ms).toLocaleDateString("en-CA").slice(5)} `; // today needs no date, and the detail has it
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
  const used = call ? [["Mode", { live: "Live", record: "Recorded", replay: "Saved reply, original figures" }[call.mode] ?? sentence(call.mode)], ["Model", call.model], ["Prompt", call.prompt_version],
      ["Time taken", `${call.latency_ms} ms`], ["Tokens in", String(call.tokens_in)], ["Tokens out", String(call.tokens_out)], ["Error", call.error]] : [];
  const more = event ? Object.entries(event.data).map(([key, value]) => [sentence(words(key)), value_(value)]) : [];
  const link = event ? facts([["This entry's link", row.hash], ["Built on", previous?.hash ?? "Nothing, this is the first entry"]]) : null;
  const only = (id, text) => id ? el("button", { type: "button", class: "plain", onclick: () => set({ search: id, agent: "", paper: "", component: "", level: "", result: "", sample: true }) }, text) : null;
  return el("div", { class: "result" },
    el("div", { class: "two" }, about, el("div", {}, more.length ? [el("h3", {}, "Payload"), facts(more)] : null, call ? [el("h3", {}, "Model call, as reported by the agent"), facts(used)] : null)),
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
  const text = rows.filter(matches).map((r) => JSON.stringify(r.event ? { type: "event", ...r.event, level: r.level, component: r.component, operation: r.operation, status: r.status, duration_ms: r.duration,
    ...(r.call ? { ai_call: r.call } : {}), change: r.change, score: r.score, hash: r.hash } : { type: "ai_call", ...r.call })).join("\n");
  const url = URL.createObjectURL(new Blob([`${text}\n`], { type: "application/x-ndjson" }));
  el("a", { href: url, download: "invigilator-log.jsonl" }).click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
