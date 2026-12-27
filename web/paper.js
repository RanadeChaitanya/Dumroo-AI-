import { api } from "./api.js";
import { bar, clock, describe, dot, el, entries, listed, plural, render, role, sentence, svg, together } from "./dom.js";
import { gossip, hires, talks } from "./team.js";

const MARKS = {
  approved: { label: "Correct", path: "M3 13 L9 20 L22 3" },
  rejected: { label: "Wrong", path: "M4 4 L20 20 M20 4 L4 20" },
  replaced: { label: "Withdrawn", path: "M4 4 L20 20 M20 4 L4 20" },
  held: { label: "On hold", path: "M8 4 V20 M16 4 V20" },
  pending: { label: "Not checked yet", path: "M12 7 a5 5 0 1 0 .01 0" },
};
const SKILLS = ["percentages", "percentage change", "discounts and tax", "profit and loss", "simple interest"];
const EXAMPLE = "5 questions for Class 7 on profit and loss and simple interest, all set at a school fair. Add a diagram to each one.";
let box, desk, choosePaper, open = "", showAll = false, lastStatus = {};
let asking = false;
let spot = {}; // the spot check asked for here: paper, seq when it began, error

export function setup(section, onChoose) {
  choosePaper = onChoose;
  const error = el("p", { class: "error", role: "alert" });
  const prompt = el("textarea", { id: "ask-prompt", rows: 4, maxlength: 600, placeholder: EXAMPLE });
  const left = el("p", { class: "left", "aria-live": "polite" });
  const writeIt = el("button", { id: "write-brief", type: "button", class: "plain", onclick: write }, "Write the brief");
  const notes = el("textarea", { id: "ask-notes", rows: 2, maxlength: 300 });
  const skills = SKILLS.map((name) => el("input", { type: "checkbox", value: name, checked: true }));
  const schoolClass = el("select", { id: "ask-class" },
    [6, 7, 8, 9, 10].map((n) => el("option", { value: n, selected: n === 8 }, `Class ${n}`)));
  const count = el("input", { id: "ask-count", type: "number", min: 1, max: 15, value: 10, required: true });
  const form = el("form", { class: "order panel", onsubmit: order },
    el("div", { class: "wish" },
      el("label", { for: "ask-prompt" }, "Describe the paper you need"), prompt,
      el("div", { class: "actions" }, writeIt,
        el("button", { type: "button", class: "quiet", onclick: () => { prompt.value = EXAMPLE; prompt.focus(); } }, "Use the example")), left),
    el("fieldset", {}, el("legend", {}, "The brief agents will get"),
      el("div", { class: "pair" }, el("label", { for: "ask-class" }, "Class"), schoolClass,
        el("label", { for: "ask-count" }, "Questions"), count),
      el("div", { class: "skills", role: "group", "aria-label": "Skills" }, skills.map((box, i) => el("label", { class: "check" }, box, sentence(SKILLS[i])))),
      el("label", { for: "ask-notes" }, "Setting and style"), notes,
      el("div", { class: "actions" }, el("button", { type: "submit" }, "Set a paper"),
        el("p", { class: "hint" }, "Only agents that have proven every ticked skill can be hired."))), error);

  // The AI only fills in the form. Nothing starts until a person sets the paper.
  async function write() {
    if (writeIt.hasAttribute("aria-disabled") || !prompt.value.trim()) return prompt.focus();
    writeIt.setAttribute("aria-disabled", "true");
    writeIt.textContent = "Writing";
    error.textContent = left.textContent = "";
    try {
      const made = await api.post("/api/brief", { prompt: prompt.value }, 90000);
      schoolClass.value = made.school_class;
      count.value = made.count;
      notes.value = made.notes;
      for (const box of skills) box.checked = made.skills.includes(box.value);
      left.textContent = made.left_out ? `Not possible: ${made.left_out}` : "Check the brief, then set the paper.";
    } catch (problem) {
      error.textContent = problem.message;
    }
    writeIt.removeAttribute("aria-disabled");
    writeIt.textContent = "Write the brief";
  }

  async function order(submit) {
    submit.preventDefault();
    const wanted = skills.filter((box) => box.checked).map((box) => box.value);
    error.textContent = wanted.length ? "" : "Tick at least one skill.";
    if (!wanted.length) return;
    try {
      const made = await api.post("/api/papers", { school_class: Number(schoolClass.value), count: Number(count.value),
        skills: wanted, notes: notes.value.trim(), prompt: prompt.value.trim() });
      open = "";
      asking = false;
      choosePaper(made.paper_id);
    } catch (problem) {
      error.textContent = problem.message;
    }
  }

  const again = el("button", { id: "new-paper", type: "button", onclick: () => { asking = !asking; show(desk); if (asking) prompt.focus(); } }, "New paper");
  box = {
    form, again,
    pick: el("div", { class: "pick" }),
    track: el("section", { class: "track panel", "aria-label": "Progress of this paper" }),
    register: el("aside", { class: "register", "aria-label": "Agents present" }),
    sheet: el("div", {}),
    team: el("div", {}),
    side: el("aside", { class: "daybook", "aria-label": "Live feed", tabindex: "-1" }),
  };
  section.append(el("h1", { class: "sr" }, "Paper"), el("div", { class: "toolbar" }, again, box.pick), form, box.track,
    el("div", { class: "desk" }, box.register, el("div", { class: "middle" }, box.sheet, box.team), box.side));
}

export function show(state) {
  desk = state;
  box.form.hidden = Boolean(state.paper) && !asking;
  box.again.parentNode.hidden = !state.paper;
  box.again.textContent = asking ? "Close" : "New paper";
  render(box.register, state.agents, () => register(state.agents));
  render(box.pick, state.papers, () => picker(state));
  box.track.hidden = !state.paper;
  render(box.track, [state.paper, spot, state.agents.map((a) => a.status), state.events.at(-1)?.seq], () => state.paper
    ? [el("ol", { class: "stages" }, stages(state).map(stage)), spotCheck(state)].filter(Boolean) : []);
  const mine = state.paper ? state.events.filter((e) => e.paper_id === state.paper.paper_id) : [];
  render(box.team, mine.filter((e) => e.action === "hired" || e.action.startsWith("discussion")).map((e) => e.seq), () => {
    const numbers = Object.fromEntries((state.paper?.questions ?? []).map((q) => [q.question_id, `Question ${q.position}`]));
    return [hires(mine, state.names), talks(mine, state.names, numbers)].filter(Boolean);
  });
  render(box.sheet, [state.paper, state.papers, open, spot, checks(state), state.agents.map((a) => a.status)], () => sheet(state));
  if (state.paper) lastStatus[state.paper.paper_id] = state.paper.status;
  if (!open) showBook();
}

function showBook() {
  // Sample history never happened here. It is on each agent's own page, labelled.
  const events = desk.events.filter((e) => e.origin === "live" && (showAll || !QUIET.has(e.action))).slice(-150);
  render(box.side, [events, showAll], () => [
    el("div", { class: "row" }, el("h2", {}, "Live feed"), el("a", { href: "#log" }, "Open the full log")),
    el("label", { class: "check" },
      el("input", { id: "show-all", type: "checkbox", checked: showAll,
        onchange: (e) => { showAll = e.target.checked; showBook(); } }), "Include routine steps"),
    events.length ? entries((showAll ? events : together(events)).toReversed(), desk.names, showAll ? describe : gossip)
      : el("p", { class: "empty" }, "Nothing has happened yet. Set a paper to begin."),
  ]);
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
        bar(agent.proven.score),
        el("span", { class: "sub" }, role(agent.claim.role)), dot(agent))))
      : el("p", { class: "empty" }, "No agents are online. Start one to see it here.")];
}

function mark(status, extra) {
  const { label, path } = MARKS[status];
  const holder = el("span", { class: `mark ${status}` });
  if (path) {
    holder.append(svg("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" }, svg("path", { d: path })));
  }
  holder.append(el("span", { class: ["approved", "pending"].includes(status) && !extra ? "sr" : "word" }, extra || label));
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

function picker({ papers, paper }) {
  if (papers.length < 2) return [];
  return [el("label", { for: "pick" }, "Showing"),
    el("select", { id: "pick", onchange: (e) => { open = ""; choosePaper(e.target.value); } },
      papers.map((p) => el("option", { value: p.paper_id, selected: p.paper_id === paper.paper_id },
        `Class ${p.school_class} ${p.topic}, ${clock(p.created)}, ${p.status}`)))];
}

// Where the paper is now. Tones: done, busy, wait, bad.
function stages({ paper, events, names, agents }) {
  const log = events.filter((e) => e.paper_id === paper.paper_id);
  const live = paper.questions.filter((q) => q.status !== "replaced");
  const n = live.length;
  const held = live.some((q) => q.status === "held");
  const missing = n < paper.count || live.some((q) => q.status === "rejected");
  const solved = live.filter((q) => q.solver_answer).length;
  const allSolved = n > 0 && solved === n;
  const suits = n > 0 && !live.some((q) => q.status === "pending");
  const check = log.findLast((e) => e.action === "spot_check");
  const outsider = log.findLast((e) => e.action === "hired" && e.data.purpose);
  const over = paper.status === "failed";
  const out = paper.status === "released";
  const name = (id) => names[id] ?? "";
  // The latest solver hired for each part. A paper that was not split has one part
  const parts = Object.values(Object.fromEntries(log.filter((e) => e.action === "hired" && e.data.role === "solver" && !e.data.purpose)
    .map((e) => [e.data.part?.join() ?? "", name(e.agent_id)])));
  const split = parts.length > 1 && [...new Set(parts)].join(" and ");
  const cheat = (id) => paper.status === "recalled" && agents.find((a) => a.agent_id === id)?.status === "suspended";
  const partner = (id, done, doing) => done ? "done" : id && doing && !missing ? "busy" : "wait";
  const list = [
    { title: "Setter writes", who: name(paper.team.setter), tone: missing ? "busy" : "done",
      now: missing ? (n ? "Rewriting" : "Writing") : plural(n, "question") },
    { title: "Solver answers", who: split || name(paper.team.solver), tone: partner(paper.team.solver, allSolved, true),
      now: allSolved ? `${n} solved, key hidden` : missing || !paper.team.solver ? "Not started" : "Solving" },
    { title: "Syllabus check", who: name(paper.team.syllabus), tone: partner(paper.team.syllabus, suits, true),
      now: suits ? `Suits Class ${paper.school_class}` : missing || !paper.team.syllabus ? "Not started" : "Checking" },
    { title: "Outside check", who: name(outsider?.agent_id),
      tone: paper.status === "verifying" || held ? "busy" : out && check ? "done" : "wait",
      now: held ? "An answer is in doubt" : paper.status === "verifying" ? (outsider ? "Solving it all again" : "Waiting for a trusted outsider") : out ? (check ? "Every key agrees" : "When someone is free") : paper.status === "recalled" ? "After the rewrite" : "Not started" },
    { title: "Release", who: "", tone: out && !held ? "done" : over || paper.status === "recalled" ? "bad" : "wait",
      now: over ? "Not released" : paper.status === "recalled" ? "Recalled" : held && out ? "In doubt" : out ? "Approved" : "Not yet" },
  ];
  list.slice(0, 3).forEach((s, i) => {
    if (cheat(paper.team[["setter", "solver", "syllabus"][i]])) Object.assign(s, { tone: "bad", now: "Caught cheating" });
  });
  return over ? list.map((s) => s.tone === "busy" ? { ...s, tone: "wait", now: "Not finished" } : s) : list;
}

const SIGNS = { done: "M5 10.5 L8.5 14 L15 6.5", bad: "M6 6 L14 14 M14 6 L6 14" };
const stage = ({ title, who, now, tone }) => el("li", { class: tone },
  svg("svg", { viewBox: "0 0 20 20", "aria-hidden": "true" }, svg("circle", { cx: 10, cy: 10, r: 9 }),
    ...(SIGNS[tone] ? [svg("path", { d: SIGNS[tone] })] : [])),
  el("h2", {}, title), el("p", { class: "now" }, now), el("p", { class: "who" }, who || "\u00a0"));

function sheet(state) {
  const { paper } = state;
  if (!paper) {
    return el("div", { class: "sheet blank" }, el("h2", {}, "No paper yet"),
      el("p", {}, "Describe a paper above, or fill in the brief yourself. The agents will find each other and start work."));
  }
  const live = paper.questions.filter((q) => q.status !== "replaced");
  const total = live.reduce((sum, q) => sum + q.marks, 0);
  const again = new Set(checks(state).filter((e) => e.action === "question_reinstated").map((e) => e.question_id));
  const redone = new Set(paper.questions.filter((q) => q.status === "replaced").map((q) => q.position));
  const extra = (q) => q.status !== "approved" ? ""
    : redone.has(q.position) ? "Rewritten" : again.has(q.question_id) ? "Checked again" : "";
  return [
    el("article", { class: "sheet" },
      stamp(paper),
      el("header", {},
        el("h2", {}, `Class ${paper.school_class} Mathematics`),
        el("p", {}, `${paper.skills.length === SKILLS.length ? sentence(paper.topic) : sentence(listed(paper.skills))}${live.length ? `, ${total} marks` : ""}`),
        paper.notes ? el("p", { class: "asked" }, `Asked for: ${paper.notes}`) : null),
      live.length ? null : el("p", { class: "waiting" }, paper.status === "failed"
        ? "This paper could not be finished, so it was not released." : `The setter is writing ${plural(paper.count, "question")}.`),
      slip(state),
      el("ol", { class: "questions" }, paper.questions.map((q) => question(q, extra(q))))),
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

// The feed keeps what agents do with each other. The rest is one tick away.
const QUIET = new Set(["message_accepted", "job_accepted", "shortlisted", "planted_passed", "job_passed", "discussion_opened"]);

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
  solver: "Solved questions", discuss_solver: "Discussed an answer", discuss_setter: "Discussed an answer", syllabus: "Checked the syllabus" };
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
