import { api } from "./api.js";
import { clock, describe, el, entries, listed, plural, render, role, sentence, standing, svg } from "./dom.js";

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
  verifying: "Every check passed. An outsider the setter did not choose is solving it again before release.",
  failed: "This paper could not be finished, so it was not released.",
};

let box, desk, choosePaper, open = "", showAll = false, lastStatus = {};
let spot = {}; // the spot check asked for here: paper, seq when it began, error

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
  render(box.sheet, [state.paper, state.papers, open, spot, checks(state), state.agents.map((a) => a.status)], () => sheet(state));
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
const REPEATS = new Set(["question_approved", "question_rejected", "question_held", "question_reinstated", "question_replaced", "message_blocked", "joined"]);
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

function mark(status, extra) {
  const { label, path } = MARKS[status];
  const holder = el("span", { class: `mark ${status}` });
  if (path) {
    holder.append(svg("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" }, svg("path", { d: path })));
  }
  holder.append(el("span", { class: status === "approved" && !extra ? "sr" : "word" }, extra || label));
  return holder;
}

function question(q, extra) {
  const answers = q.solver_answer ? `Key ${q.answer}, solver got ${q.solver_answer}` : `Key ${q.answer}, not solved yet`;
  return el("li", { class: `q ${q.status}${open === q.question_id ? " open" : ""}` },
    mark(q.status, extra),
    el("button", { id: `q-${q.question_id}`, class: "ask", type: "button",
      "aria-pressed": String(open === q.question_id), onclick: () => openHistory(q) },
      el("span", { class: "no" }, `${q.position}.`), el("span", { class: "text" }, q.text)),
    el("span", { class: "marks" }, `[${q.marks}]`),
    el("p", { class: "key" }, answers, q.note ? el("span", { class: "note" }, q.note) : null));
}

// Everything the log says about the check after release, oldest first.
const CHECKS = new Set(["spot_check", "question_held", "question_reinstated", "question_rejected", "question_replaced",
  "paper_recalled", "paper_released", "work_wrong", "work_recalled"]);
function checks({ paper, events }) {
  return paper ? events.filter((e) => e.paper_id === paper.paper_id && CHECKS.has(e.action)) : [];
}

const numbered = (all) => `${all.length === 1 ? "Question" : "Questions"} ${listed(all)}`;
const areWord = (all) => (all.length === 1 ? "is" : "are");

// The server lists replaced versions only on papers that have been recalled.
const wasRecalled = (paper) => paper.status === "recalled" || paper.questions.some((q) => q.status === "replaced");

function slip(state) {
  const { paper, agents } = state;
  const at = (...wanted) => [...new Set(paper.questions.filter((q) => wanted.includes(q.status)).map((q) => q.position))];
  const held = at("held");
  if (!wasRecalled(paper)) {
    return held.length ? el("section", { class: "slip" }, el("h3", {}, "An outside check disagrees with this paper"),
      el("p", {}, `${numbered(held)} ${areWord(held)} on hold until a second independent solver has checked.`)) : null;
  }
  const log = checks(state);
  // Blame comes straight after the recall and before the first question is turned down.
  // Later slips, such as one in a rewrite, belong to somebody else's work.
  const recall = log.findLast((e) => e.action === "paper_recalled");
  const after = log.filter((e) => e.seq > recall?.seq);
  const turned = after.filter((e) => e.action === "question_rejected" || e.action === "question_replaced");
  const proven = after.filter((e) => e.action === "work_wrong" && !(e.seq > turned[0]?.seq));
  const blamed = new Set((proven.length ? proven : after.filter((e) => e.action === "work_recalled")).map((e) => e.agent_id));
  const guilty = agents.filter((a) => blamed.has(a.agent_id)).sort((a, b) => a.claim.role < b.claim.role ? -1 : 1);
  const out = guilty.filter((a) => a.status === "suspended").map((a) => a.claim.name);
  // Versions rewritten before the first release are also marked replaced, so go by the log.
  const withdrawn = new Set(turned.map((e) => e.question_id));
  const wrong = withdrawn.size
    ? [...new Set(paper.questions.filter((q) => withdrawn.has(q.question_id)).map((q) => q.position))]
    : recall ? [] : at("replaced", "rejected");
  const why = recall?.reason;
  const live = paper.questions.filter((q) => q.status !== "replaced");
  const missing = wrong.filter((n) => !live.some((q) => q.position === n && q.status !== "rejected"));
  const waiting = at("pending");
  const fixed = paper.status === "released";
  const kept = live.filter((q) => q.status === "approved" && !wrong.includes(q.position)).length;
  const now = [
    missing.length ? `${numbered(missing)} ${areWord(missing)} being rewritten.` : "",
    waiting.length ? `The new ${waiting.length === 1 ? "version" : "versions"} of ${numbered(waiting).toLowerCase()} ${areWord(waiting)} being checked.` : "",
    held.length ? `${numbered(held)} ${areWord(held)} on hold until solved again.` : "",
    fixed && wrong.length ? `${numbered(wrong)} ${wrong.length === 1 ? "was" : "were"} rewritten and passed every check.` : "",
    kept ? `${wrong.length || held.length ? "The other" : "All"} ${plural(kept, "question")} held up, so ${kept === 1 ? "it stays" : "they stay"}.` : "",
  ].filter(Boolean).join(" ");
  const row = (title, text) => text ? [el("dt", {}, title), el("dd", {}, text)] : [];
  return el("section", { class: `slip${fixed ? " done" : ""}` },
    el("h3", {}, fixed ? "Recalled after release, then corrected" : "Recalled after release"),
    el("dl", {},
      row("What was wrong", [why ? `${why.replace(/\.$/, "")}.` : "", wrong.length ? `${numbered(wrong)} ${wrong.length === 1 ? "was" : "were"} withdrawn.` : ""].filter(Boolean).join(" ")),
      row("Who is responsible", guilty.length
        ? `${listed(guilty.map((a, i) => `${a.claim.name} ${a.claim.role === "setter" ? "wrote" : "approved"} `
            + (i ? "them" : proven.length ? "the wrong answers" : "questions in it")))}.`
          + (out.length ? ` ${listed(out)} ${out.length === 1 ? "is" : "are"} suspended.` : "") : ""),
      row(fixed ? "What was done" : "What happens now", now)));
}

function spotCheck(state) {
  const { paper, names } = state;
  if (paper.status !== "released" || paper.questions.some((q) => q.status === "held")) return null;
  const mine = spot.paper === paper.paper_id ? spot : {};
  const last = checks(state).findLast((e) => e.action === "spot_check");
  const checked = Boolean(last);
  const busy = mine.seq !== undefined && !mine.error && !(checked && last.seq > mine.seq);
  return el("div", { class: "spot" },
    el("button", { id: "spot-check", type: "button", class: "plain", "aria-disabled": busy ? "true" : undefined,
      onclick: () => busy || startSpotCheck(paper.paper_id) }, busy ? "Checking" : checked ? "Check it again" : "Check it now"),
    el("p", {}, busy ? "An agent that never worked on this paper is solving it again."
      : checked ? `${last.agent_id ? `Last checked by ${names[last.agent_id] ?? last.agent_id}. ` : ""}${last.reason}.`
        : "No outsider has solved this paper yet. It will be checked as soon as one is free."),
    mine.error ? el("p", { class: "error", role: "alert" }, mine.error) : null);
}

async function startSpotCheck(paperId) {
  const begun = { paper: paperId, seq: desk.events.at(-1)?.seq ?? 0 };
  spot = begun;
  show(desk);
  try {
    await api.post(`/api/papers/${encodeURIComponent(paperId)}/spot-check`);
  } catch (problem) {
    if (spot === begun) spot = { ...begun, error: problem.message };
    show(desk);
  }
}

function stamp(paper) {
  const seen = lastStatus[paper.paper_id];
  const fresh = seen && seen !== paper.status ? " fresh" : "";
  if (paper.questions.some((q) => q.status === "held") && paper.status === "released") return null; // in doubt
  if (paper.status === "released") {
    return el("p", { class: `stamp ok${fresh}` }, "Approved",
      wasRecalled(paper) ? el("span", {}, "after correction") : null);
  }
  if (paper.status === "recalled") return el("p", { class: `stamp${fresh}` }, "Recalled");
  return null;
}

function sheet(state) {
  const { paper, papers, names } = state;
  if (!paper) {
    return el("div", { class: "sheet blank" }, el("h2", {}, "No paper yet"),
      el("p", {}, "Choose a class and a number of questions above, then set a paper. The agents will find each other and start work."));
  }
  const live = paper.questions.filter((q) => q.status !== "replaced");
  const done = live.filter((q) => q.status === "approved").length;
  const total = live.reduce((sum, q) => sum + q.marks, 0);
  const progress = PROGRESS[paper.status];
  const again = new Set(checks(state).filter((e) => e.action === "question_reinstated").map((e) => e.question_id));
  const redone = new Set(paper.questions.filter((q) => q.status === "replaced").map((q) => q.position));
  const extra = (q) => q.status !== "approved" ? ""
    : redone.has(q.position) ? "Rewritten" : again.has(q.question_id) ? "Checked again" : "";
  return [
    papers.length > 1 ? el("p", { class: "pick" }, el("label", { for: "pick" }, "Showing"),
      el("select", { id: "pick", onchange: (e) => { open = ""; choosePaper(e.target.value); } },
        papers.map((p) => el("option", { value: p.paper_id, selected: p.paper_id === paper.paper_id },
          `Class ${p.school_class} ${p.topic}, ${clock(p.created)}, ${p.status}`)))) : null,
    spotCheck(state),
    el("article", { class: "sheet" },
      stamp(paper),
      el("header", {},
        el("h2", {}, `Class ${paper.school_class} Mathematics`),
        el("p", {}, sentence(paper.topic)),
        el("p", {}, live.length ? `Maximum marks: ${total}` : "")),
      progress ? el("p", { class: "progress" }, progress, live.length ? ` ${done} of ${live.length} approved.` : "") : null,
      slip(state),
      el("ol", { class: "questions" }, paper.questions.map((q) => question(q, extra(q)))),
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

// A question's log, told in the order it happened. Routine messages are left out.
const ROUTINE = new Set(["message_accepted", "job_accepted", "shortlisted", "job_passed"]);
const WORK = {
  setter: "wrote it, with an answer and a formula",
  solver: "solved it from the wording, without seeing the key",
  syllabus: "checked that it suits the class and topic",
};
const STORY = {
  question_approved: "The network approved it",
  question_rejected: "The network turned it down",
  question_held: "It was put on hold",
  question_reinstated: "It was checked again and kept",
  question_replaced: "It was withdrawn and a new version was written",
};
function tell(event, names) {
  const work = event.action === "result_received"
    && WORK[desk.agents.find((a) => a.agent_id === event.agent_id)?.claim.role];
  return work ? `${names[event.agent_id]} ${work}` : STORY[event.action] ?? describe(event, names);
}

const PURPOSE = { setter: "Wrote questions", rewrite: "Rewrote questions", choose_partner: "Chose a partner",
  solver: "Solved questions", syllabus: "Checked the syllabus" };
const purpose = (version) => PURPOSE[version.replace(/-[^-]*$/, "")] ?? version;

function historyOf({ question: q, events, ai_calls: calls }) {
  return [
    el("dl", { class: "facts" },
      el("dt", {}, "Formula"), el("dd", {}, q.formula),
      el("dt", {}, "Setter's answer"), el("dd", {}, q.answer),
      el("dt", {}, "Solver's answer"), el("dd", {}, q.solver_answer || "None yet")),
    entries(events.filter((e) => !ROUTINE.has(e.action)), desk.names, tell),
    el("h3", {}, "AI calls, as reported by the agents"),
    calls.length ? el("ul", { class: "calls" }, calls.map((c) =>
      el("li", {}, el("strong", {}, desk.names[c.agent_id] ?? c.agent_id),
        ...(c.mode === "scripted" ? [el("span", {}, "Followed a script, no AI used")] : [
          el("span", {}, `${purpose(c.prompt_version)} with ${c.model}`),
          el("span", { class: "sub" }, `${c.mode === "replay" ? "Saved reply, originally" : sentence(c.mode)}`
            + ` ${(c.latency_ms / 1000).toFixed(1)} seconds, ${c.tokens_in} tokens in and ${c.tokens_out} out`)]),
        c.error ? el("span", { class: "error" }, c.error) : null)))
      : el("p", { class: "empty" }, "None recorded for this question."),
  ];
}
