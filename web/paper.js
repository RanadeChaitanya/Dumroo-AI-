import { api } from "./api.js";
import { clock, el, entries, plural, render, role, sentence, standing } from "./dom.js";

const SVG = "http://www.w3.org/2000/svg";
const MARKS = {
  approved: { label: "Correct", path: "M3 13 L9 20 L22 3" },
  rejected: { label: "Wrong", path: "M4 4 L20 20 M20 4 L4 20" },
  replaced: { label: "Withdrawn", path: "M4 4 L20 20 M20 4 L4 20" },
  held: { label: "On hold", path: "M8 4 V20 M16 4 V20" },
  pending: { label: "Not checked yet" },
};
const PROGRESS = {
  writing: "The setter is writing this paper.",
  checking: "This paper is being checked.",
  failed: "This paper could not be finished, so it was not released.",
};

let box, desk, choosePaper, open = "", showAll = false, lastStatus = {};

export function setup(section, onChoose) {
  choosePaper = onChoose;
  const error = el("p", { class: "error", role: "alert" });
  const schoolClass = el("select", { id: "ask-class" },
    [6, 7, 8, 9, 10].map((n) => el("option", { value: n, selected: n === 8 }, `Class ${n}`)));
  const count = el("input", { id: "ask-count", type: "number", min: 1, max: 15, value: 10, required: true });
  const form = el("form", { class: "order", onsubmit: order },
    el("label", { for: "ask-class" }, "Percentages paper for"), schoolClass,
    el("label", { for: "ask-count" }, "Questions"), count,
    el("button", { type: "submit" }, "Set a paper"), error);

  async function order(submit) {
    submit.preventDefault();
    error.textContent = "";
    try {
      const made = await api.post("/api/papers",
        { topic: "percentages", school_class: Number(schoolClass.value), count: Number(count.value) });
      open = "";
      choosePaper(made.paper_id);
    } catch (problem) {
      error.textContent = problem.message;
    }
  }

  box = {
    register: el("aside", { class: "register", "aria-label": "Agents present" }),
    sheet: el("div", { class: "middle" }),
    side: el("aside", { class: "daybook", "aria-label": "Day book", tabindex: "-1" }),
  };
  section.append(el("h1", { class: "sr" }, "Paper"), form,
    el("div", { class: "desk" }, box.register, box.sheet, box.side));
}

export function show(state) {
  desk = state;
  render(box.register, state.agents, () => register(state.agents));
  render(box.sheet, [state.paper, state.papers, open], () => sheet(state));
  if (state.paper) lastStatus[state.paper.paper_id] = state.paper.status;
  if (!open) showBook();
}

function showBook() {
  // Sample history never happened here. It is on each agent's own page, labelled.
  const events = desk.events.filter((e) => e.origin === "live" && (showAll || e.action !== "message_accepted")).slice(-150);
  render(box.side, [events, showAll], () => [
    el("h2", {}, "Day book"),
    el("label", { class: "check" },
      el("input", { id: "show-all", type: "checkbox", checked: showAll,
        onchange: (e) => { showAll = e.target.checked; showBook(); } }), "Include every message"),
    events.length ? entries((showAll ? events : together(events)).toReversed(), desk.names)
      : el("p", { class: "empty" }, "Nothing has happened yet. Set a paper to begin."),
  ]);
}

// Ten approvals, or forty blocked fake reviews, read better as one line.
const REPEATS = new Set(["question_approved", "message_blocked", "joined"]);
function together(events) {
  const lines = [];
  for (const event of events) {
    const last = lines.at(-1);
    const same = last?.action === event.action && last.paper_id === event.paper_id
      && (event.action !== "message_blocked" || last.reason === event.reason);
    if (REPEATS.has(event.action) && same) {
      lines[lines.length - 1] = { ...event, count: (last.count ?? 1) + 1,
        reason: last.reason === event.reason ? event.reason : "" };
    } else lines.push(event);
  }
  return lines;
}

function register(all) {
  // Suspended agents stay listed, because who was thrown out matters
  const agents = all.filter((a) => a.online || a.status !== "active");
  const away = all.length - agents.length;
  return [el("h2", {}, "Agents present"),
    away ? el("p", { class: "hint" }, `${away} more offline, listed under Agents.`) : "",
    agents.length ? el("ul", {}, agents.map((agent) =>
      el("li", { class: agent.status === "suspended" ? "out" : undefined },
        el("a", { id: `reg-${agent.agent_id}`, href: `#agents/${encodeURIComponent(agent.agent_id)}` },
          agent.claim.name),
        el("span", { class: "score" }, el("span", { class: "sr" }, "Score "), String(agent.proven.score)),
        el("span", { class: "sub" }, `${role(agent.claim.role)} from ${agent.owner}`),
        el("span", { class: "state" }, standing(agent)))))
      : el("p", { class: "empty" }, "No agents are online. Start one to see it here.")];
}

function mark(status) {
  const { label, path } = MARKS[status];
  const holder = el("span", { class: `mark ${status}` });
  if (path) {
    const svg = document.createElementNS(SVG, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    const line = document.createElementNS(SVG, "path");
    line.setAttribute("d", path);
    svg.append(line);
    holder.append(svg);
  }
  holder.append(el("span", { class: status === "approved" ? "sr" : "word" }, label));
  return holder;
}

function question(q) {
  const answers = q.solver_answer ? `Key ${q.answer}, solver got ${q.solver_answer}` : `Key ${q.answer}, not solved yet`;
  return el("li", { class: `q ${q.status}${open === q.question_id ? " open" : ""}` },
    mark(q.status),
    el("button", { id: `q-${q.question_id}`, class: "ask", type: "button",
      "aria-pressed": String(open === q.question_id), onclick: () => openHistory(q) },
      el("span", { class: "no" }, `${q.position}.`), el("span", { class: "text" }, q.text)),
    el("span", { class: "marks" }, `[${q.marks}]`),
    el("p", { class: "key" }, answers, q.note ? el("span", { class: "note" }, q.note) : null));
}

function stamp(paper) {
  const seen = lastStatus[paper.paper_id];
  const fresh = seen && seen !== paper.status ? " fresh" : "";
  if (paper.status === "released") return el("p", { class: `stamp ok${fresh}` }, "Approved");
  if (paper.status === "recalled") return el("p", { class: `stamp${fresh}` }, "Recalled");
  return null;
}

function sheet({ paper, papers, names }) {
  if (!paper) {
    return el("div", { class: "sheet blank" }, el("h2", {}, "No paper yet"),
      el("p", {}, "Choose a class and a number of questions above, then set a paper. The agents will find each other and start work."));
  }
  const live = paper.questions.filter((q) => q.status !== "replaced");
  const done = live.filter((q) => q.status === "approved").length;
  const total = live.reduce((sum, q) => sum + q.marks, 0);
  const progress = PROGRESS[paper.status];
  return [
    papers.length > 1 ? el("p", { class: "pick" }, el("label", { for: "pick" }, "Showing"),
      el("select", { id: "pick", onchange: (e) => { open = ""; choosePaper(e.target.value); } },
        papers.map((p) => el("option", { value: p.paper_id, selected: p.paper_id === paper.paper_id },
          `Class ${p.school_class} ${p.topic}, ${clock(p.created)}, ${p.status}`)))) : null,
    el("article", { class: "sheet" },
      stamp(paper),
      el("header", {},
        el("h2", {}, `Class ${paper.school_class} Mathematics`),
        el("p", {}, sentence(paper.topic)),
        el("p", {}, live.length ? `Maximum marks: ${total}` : "")),
      progress ? el("p", { class: "progress" }, progress, live.length ? ` ${done} of ${live.length} approved.` : "") : null,
      el("ol", { class: "questions" }, paper.questions.map(question)),
      el("footer", {}, ["setter", "solver", "syllabus"].map((key) =>
        el("p", {}, el("span", { class: "signed" }, names[paper.team[key]] ?? "Not hired yet"),
          el("span", {}, role(key)))))),
  ].filter(Boolean);
}

async function openHistory(q) {
  open = q.question_id;
  show(desk);
  const side = (data, ...children) => render(box.side, data, () => [
    el("div", { class: "row" }, el("h2", {}, `Question ${q.position} history`),
      el("button", { id: "close-history", class: "quiet", type: "button", onclick: closeHistory }, "Close")),
    ...children]);
  side([q.question_id, "loading"], el("p", { class: "empty" }, "Loading."));
  box.side.focus();
  try {
    const trace = await api.trace(q.question_id);
    if (open !== q.question_id) return; // another question was opened meanwhile
    side([q.question_id, trace], ...historyOf(trace));
  } catch (problem) {
    if (open === q.question_id) side([q.question_id, "failed"], el("p", { class: "error" }, problem.message));
  }
}

function closeHistory() {
  const last = open;
  open = "";
  show(desk);
  document.getElementById(`q-${last}`)?.focus();
}

function historyOf({ question: q, events, ai_calls: calls }) {
  return [
    el("dl", { class: "facts" },
      el("dt", {}, "Formula"), el("dd", {}, q.formula),
      el("dt", {}, "Setter's answer"), el("dd", {}, q.answer),
      el("dt", {}, "Solver's answer"), el("dd", {}, q.solver_answer || "None yet")),
    entries(events.filter((e) => e.action !== "message_accepted"), desk.names),
    el("h3", {}, "AI calls, as reported by the agents"),
    calls.length ? el("ul", { class: "calls" }, calls.map((c) =>
      el("li", {}, el("strong", {}, desk.names[c.agent_id] ?? c.agent_id),
        el("span", {}, c.mode === "scripted" ? "Followed a script, no AI used"
          : `${c.model}, ${c.mode}, ${(c.latency_ms / 1000).toFixed(1)} seconds, ${plural(c.tokens_in + c.tokens_out, "token")}`),
        c.error ? el("span", { class: "error" }, c.error) : null)))
      : el("p", { class: "empty" }, "None recorded for this question."),
  ];
}
