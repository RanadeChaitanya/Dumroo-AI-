import { agentLink } from "../hover.js";
import { clock, el, facts, plural, render, role, sentence, words } from "../dom.js";

// The live view of one paper: a column for each agent, messages as arrows, tools and model calls as chips.
const HUB = "server";
const KINDS = { message: "Messages", tool: "Tool calls", model: "Model calls", decision: "Decisions" };
const ASKED = { answer_unit: "answer units", working_steps: "steps of working" };
const GROUPS = { applied: "applied", passed_over: "did not apply", question_approved: "approved", question_rejected: "rejected",
  question_held: "on hold", question_reinstated: "reinstated", question_replaced: "withdrawn", planted_passed: "planted passed" };
const GROUP_TITLES = { applied: (n) => plural(n, "application"), planted_passed: (n) => `${plural(n, "planted question")} passed` };
const FAILED = new Set(["planted_failed", "question_rejected", "work_wrong", "job_abandoned", "agent_suspended", "message_blocked",
  "paper_failed", "paper_recalled", "work_recalled", "question_held"]);

// One log entry as { kind, type, from, to, title, note }. `to` is empty for work an agent does by itself.
function translate(event, jobs, setter) {
  const { action, agent_id: me, data, reason: note } = event;
  const boss = jobs[event.job_id]?.by ?? HUB;
  const message = (type, from, to, title) => ({ kind: "message", type, from, to, title, note });
  const own = (kind, at, title, more = note) => ({ kind, type: "", from: at, to: "", title, note: more });
  switch (action) {
    case "paper_requested": return own("decision", HUB, "Request accepted", "");
    case "hired": return message("JOB_OFFER", data.by === "human" ? HUB : data.by, me, data.purpose ? "Verify this paper" : `Offer: ${role(data.role).toLowerCase()}`);
    case "job_accepted": return message("ACCEPT", me, boss, "Accepted");
    case "job_declined": return message("DECLINE", me, boss, "Declined");
    case "job_posted": return message("FIND_PARTNER", me, HUB, `Find a ${role(data.role).toLowerCase()}`);
    case "shortlisted": return message("SHORTLIST", HUB, me, `Shortlist of ${data.candidates.length}`);
    case "result_received": return message("RESULT", me, HUB, `Result: ${plural(data.items, "item")}`);
    case "query_sent": return message("QUERY", me, data.to, `Ask: ${ASKED[data.about]}`);
    case "query_answered": return message("ANSWER", me || HUB, data.to, `Reply: ${ASKED[data.about]}`);
    case "discussion_opened": return message("DISCUSS", HUB, me, "Answers differ");
    case "discussion_turn": return message("DISCUSS", me, me === setter ? jobs[event.job_id]?.agent ?? HUB : setter, note.replace(/^It /, ""));
    case "spot_check": return me ? message("RESULT", me, HUB, "Verification") : own("decision", HUB, "Verification");
    case "job_passed": return message("VERDICT", HUB, me, "Work passed");
    case "work_wrong": case "job_abandoned": case "agent_suspended": case "work_recalled":
      return message("VERDICT", HUB, me, LABEL[action]);
    case "message_blocked": return message(data.type ?? "", me || HUB, me ? HUB : "", "Blocked");
    case "agent_step": return own(data.kind, me, data.name);
    default: return own("decision", HUB, LABEL[action] ?? sentence(words(action)));
  }
}
const LABEL = { work_wrong: "Wrong work", job_abandoned: "Not delivered", agent_suspended: "Suspended", work_recalled: "Work recalled",
  paper_released: "Paper released", paper_failed: "Paper not released", paper_recalled: "Paper recalled",
  discussion_closed: "Discussion closed", planted_failed: "Planted question failed" };

export function trace(events, setter) {
  const jobs = {}, rows = [];
  for (const event of events) {
    if (event.action === "message_accepted") continue; // the entry for what it did follows
    if (event.action === "hired") jobs[event.job_id] = { by: event.data.by === "human" ? HUB : event.data.by, agent: event.agent_id };
    const last = rows.at(-1);
    if (GROUPS[event.action] && last?.action === event.action) {
      last.events.push(event);
      const n = last.events.length;
      last.title = GROUP_TITLES[event.action]?.(n) ?? `${plural(n, "question")} ${GROUPS[event.action]}`;
      continue;
    }
    const row = { ...translate(event, jobs, setter), seq: event.seq, time: event.time, action: event.action, events: [event] };
    if (GROUPS[event.action]) row.title = GROUP_TITLES[event.action]?.(1) ?? `1 question ${GROUPS[event.action]}`;
    row.tone = FAILED.has(event.action) ? "bad" : event.data.flagged ? "flag" : "";
    rows.push(row);
  }
  return rows;
}

let kind = "", seen = 0, paper = "";
const open = new Set();

export function setup(box, redraw) {
  const set = (change) => () => { change(); redraw(); };
  box.classList.add("activity");
  const parts = { bar: el("div", { class: "activity-bar" }), body: el("div", { class: "activity-body", tabindex: "0", role: "region", "aria-label": "Message flow" }) };
  box.append(parts.bar, parts.body);
  return { ...parts, set };
}

export function show(parts, state) {
  const { bar, body, set } = parts;
  const mine = state.events.filter((e) => e.origin === "live" && e.paper_id === state.paper.paper_id);
  const rows = trace(mine, state.paper.team.setter);
  if (paper !== state.paper.paper_id) { paper = state.paper.paper_id; seen = 0; open.clear(); }
  const busy = !["released", "failed"].includes(state.paper.status);
  const count = (k) => rows.filter((r) => r.kind === k).length;
  render(bar, [rows.length, kind], () => [
    el("div", { class: "chips", role: "group", "aria-label": "Show" }, [["", "All", rows.length], ...Object.entries(KINDS).map(([k, t]) => [k, t, count(k)])].map(([k, text, n]) =>
      el("button", { id: `kind-${k || "all"}`, type: "button", class: `chip ${k}`, "aria-pressed": String(kind === k), onclick: set(() => { kind = k; }) }, text, el("b", {}, String(n)))))]);
  const lanes = [HUB, ...new Set(rows.filter((r) => r.action === "hired").map((r) => r.to))];
  const shown = rows.filter((r) => !kind || r.kind === kind);
  const following = body.scrollHeight - body.scrollTop - body.clientHeight < 60;
  render(body, [shown.map((r) => [r.seq, r.events.length]), [...open], lanes, state.names, state.agents.map((a) => [a.status, a.working]), busy], () =>
    !shown.length ? el("p", { class: "empty" }, "Waiting for the first event.") : flow(shown, rows, lanes, state, set, busy));
  if (following && !open.size) body.scrollTop = body.scrollHeight;
  seen = rows.at(-1)?.seq ?? 0;
}

const nameOf = (id, state) => id === HUB ? "Coordinator" : state.names[id] ?? id;
const middle = (lane) => 3 + 2 * lane; // each lane is two grid columns, after one for the time

function flow(shown, rows, lanes, state, set, busy) {
  const columns = `3.9rem repeat(${lanes.length * 2}, minmax(3.1rem, 1fr))`;
  const grid = (node) => { node.style.gridTemplateColumns = columns; return node; };
  const at = (node, from, to) => { node.style.gridColumn = `${from} / ${to}`; return node; };
  const heads = grid(el("div", { class: "lanes" }, lanes.map((id, i) => at(head(id, rows, state, busy), 2 + 2 * i, 4 + 2 * i))));
  const lines = grid(el("div", { class: "lifelines", "aria-hidden": "true" }, lanes.map((_, i) => at(el("i", {}), middle(i), middle(i) + 1))));
  return [heads, el("div", { class: "flow" }, lines, el("ol", {}, shown.map((row) => {
    const from = Math.max(0, lanes.indexOf(row.from)), to = row.to ? lanes.indexOf(row.to) : -1;
    const arrow = to >= 0 && to !== from;
    const label = el("button", { id: `ev-${row.seq}`, type: "button", "aria-expanded": String(open.has(row.seq)), "data-decision": row.action === "hired" && row.events[0].data.candidates ? String(row.seq) : undefined, onclick: set(() => open.delete(row.seq) || open.add(row.seq)),
      class: arrow ? `arrow ${to > from ? "right" : "left"}` : `step ${row.kind}`,
      "aria-label": `${nameOf(row.from, state)}${arrow ? ` to ${nameOf(row.to, state)}` : ""}: ${row.title}` },
    el("span", {}, row.title), arrow ? el("code", {}, row.type) : row.kind === "tool" || row.kind === "model" ? el("small", {}, result(row)) : null);
    at(label, arrow ? middle(Math.min(from, to)) : 2 + 2 * from, arrow ? middle(Math.max(from, to)) : 4 + 2 * from);
    return grid(el("li", { class: `${row.tone}${row.seq > seen ? " new" : ""}` }, el("time", {}, clock(row.time)), label, open.has(row.seq) ? payload(row, state) : null));
  })))];
}

const result = ({ kind: k, events: [{ data, reason }] }) => k === "model" ? reason : data.checked ? `${data.checked - data.flagged}/${data.checked} clear` : "nothing to check";

function head(id, rows, state, busy) {
  const agent = state.agents.find((a) => a.agent_id === id);
  const mine = rows.filter((r) => r.from === id || r.to === id), last = mine.at(-1);
  const out = agent && agent.status !== "active";
  const active = busy && agent?.working && !out;
  const doing = out ? sentence(agent.status) : id === HUB ? (busy ? "Routing" : "Idle") : !active ? "Idle"
    : last?.kind === "model" ? last.title : last?.type === "QUERY" && last.from === id ? "Waiting for a reply" : last?.kind === "tool" ? "Using tools" : "Working";
  return el("div", { class: `lane ${out ? "bad" : active ? "on" : ""}` },
    id === HUB ? el("strong", {}, "Coordinator") : agentLink(id, state.names),
    el("span", {}, id === HUB ? "Network" : role(agent?.claim.role)), el("em", {}, doing));
}

function payload(row, state) {
  const [{ seq, data, job_id: job, agent_id: agent }] = row.events;
  const values = data.values && Object.entries(data.values).map(([q, v]) => `${q} ${v}`).join(", ");
  return el("div", { class: "payload" }, facts([
    ["From", nameOf(row.from, state)], ["To", row.to && nameOf(row.to, state)], ["Protocol type", row.type && el("code", {}, row.type)],
    ["About", row.kind === "decision" && agent ? nameOf(agent, state) : ""], ["Job", job],
    ["Detail", row.note], ["Working", data.working && el("code", {}, data.working)], ["Questions asked about", data.questions && String(data.questions)], ["Values", values],
    ["Checked", row.kind === "tool" ? plural(data.checked, "item") : ""], ["Skills", data.skills?.join?.(", ")],
    ["Agents", row.action === "applied" ? row.events.map((e) => nameOf(e.agent_id, state)).join(", ") : ""],
    ["Questions", row.action.startsWith("question_") ? row.events.map((e) => state.names[e.question_id]?.replace("Question ", "") ?? "earlier version").join(", ") : ""]]),
  data.items?.length ? el("ul", {}, data.items.map((item) => el("li", {}, item))) : null,
  row.kind === "tool" || row.kind === "model" ? el("p", { class: "hint" }, "Reported by the agent.") : null,
  el("a", { href: `#log/${seq}` }, `Audit entry ${seq}`));
}
