import { api } from "../api.js";
import * as activity from "./activity.js";
import { badge, clock, describe, el, entries, listed, plural, render, role, sentence, svg, table } from "../dom.js";
import { checkText, records } from "../records.js";
import { agentLink } from "../hover.js";
import * as runtime from "./runtime.js";
import * as strike from "./strike.js";
import * as story from "./story.js";
import * as selection from "./selection.js";
import { talks } from "./team.js";

const MARKS = {
  approved: { label: "Correct", path: "M3 13 L9 20 L22 3" },
  rejected: { label: "Wrong", path: "M4 4 L20 20 M20 4 L4 20" },
  replaced: { label: "Withdrawn", path: "M4 4 L20 20 M20 4 L4 20" },
  held: { label: "On hold", path: "M8 4 V20 M16 4 V20" },
  pending: { label: "Not checked yet", path: "M12 7 a5 5 0 1 0 .01 0" },
};
const SKILLS = ["percentages", "percentage change", "discounts and tax", "profit and loss", "simple interest"];
const EXAMPLE = "5 questions for Class 7 on profit and loss and simple interest, all set at a school fair. Add a diagram to each one.";
let box, desk, choosePaper, open = "", lastStatus = {};
let asking = false;
let spot = {}; // the spot check asked for here: paper, seq when it began, error

export function setup(section, onChoose, onAttack) {
  choosePaper = onChoose;
  const error = el("p", { class: "error", role: "alert" });
  const prompt = el("textarea", { id: "ask-prompt", rows: 3, maxlength: 600, placeholder: EXAMPLE });
  const left = el("p", { class: "left", "aria-live": "polite" });
  const writeIt = el("button", { id: "write-brief", type: "button", onclick: write }, "Draft the brief");
  const notes = el("textarea", { id: "ask-notes", rows: 2, maxlength: 300 });
  const skills = SKILLS.map((name) => el("input", { type: "checkbox", value: name, checked: true }));
  const schoolClass = el("select", { id: "ask-class" },
    [6, 7, 8, 9, 10].map((n) => el("option", { value: n, selected: n === 8 }, `Class ${n}`)));
  const count = el("input", { id: "ask-count", type: "number", min: 1, max: 15, value: 10, required: true });
  const details = el("details", {}, el("summary", {}, "Fill in the details yourself"),
    el("fieldset", {}, el("legend", { class: "sr" }, "Brief sent to the agents"),
      el("div", { class: "pair" }, el("label", { for: "ask-class" }, "Class"), schoolClass,
        el("label", { for: "ask-count" }, "Questions"), count),
      el("div", { class: "skills", role: "group", "aria-label": "Skills" }, skills.map((box, i) => el("label", { class: "check" }, box, sentence(SKILLS[i])))),
      el("label", { for: "ask-notes" }, "Context"), notes,
      el("div", { class: "actions" }, el("button", { type: "submit" }, "Start the agents"))));
  const form = el("form", { class: "order", onsubmit: order },
    el("h1", {}, "Agents from different owners find each other, prove who they are, and get hired on checked work."),
    el("label", { for: "ask-prompt" }, "What should they make?"), prompt,
    el("div", { class: "actions" }, writeIt,
      el("button", { type: "button", class: "quiet", onclick: () => { prompt.value = EXAMPLE; prompt.focus(); } }, "Use the example"),
      el("a", { href: "#report" }, "Run the full demo with three attacks")), left, details, error);

  // The AI only fills in the form. Nothing starts until a person sets the paper.
  async function write() {
    if (writeIt.hasAttribute("aria-disabled") || !prompt.value.trim()) return prompt.focus();
    writeIt.setAttribute("aria-disabled", "true");
    writeIt.textContent = "Drafting";
    error.textContent = left.textContent = "";
    try {
      const made = await api.post("/api/brief", { prompt: prompt.value }, 90000);
      schoolClass.value = made.school_class;
      count.value = made.count;
      notes.value = made.notes;
      for (const box of skills) box.checked = made.skills.includes(box.value);
      details.open = true;
      left.textContent = made.left_out ? `Not possible: ${made.left_out}` : "Brief ready. Check it, then start the agents.";
    } catch (problem) {
      error.textContent = problem.message;
    }
    writeIt.removeAttribute("aria-disabled");
    writeIt.textContent = "Draft the brief";
  }

  async function order(submit) {
    submit.preventDefault();
    const wanted = skills.filter((box) => box.checked).map((box) => box.value);
    error.textContent = wanted.length ? "" : "Choose at least one skill.";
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

  const again = el("button", { id: "new-paper", type: "button", onclick: () => { asking = !asking; show(desk); if (asking) prompt.focus(); } }, "New request");
  const pane = (name) => el("section", { id: `pane-${name}`, role: "tabpanel", "aria-labelledby": `tab-${name}` });
  const panes = Object.fromEntries(Object.keys(TABS).map((name) => [name, pane(name)]));
  runtime.setup(panes.runtime);
  box = {
    form, again,
    ready: el("section", { class: "ready", "aria-label": "Agents online" }),
    title: el("div", { class: "title" }),
    pick: el("div", { class: "pick" }),
    track: el("section", { class: "track", "aria-label": "Progress" }),
    tabs: el("div", { class: "tabs", role: "tablist", "aria-label": "Run" }),
    panes, activity: activity.setup(panes.flow, () => show(desk)),
    sheet: el("div", { class: "side", tabindex: "-1" }),
  };
  panes.paper.append(box.sheet);
  box.desk = el("div", { class: "run" }, box.tabs, Object.values(panes));
  section.append(el("div", { class: "toolbar" }, box.title, box.pick, again), form, box.track);
  strike.setup(section, onAttack);
  section.append(box.ready, box.desk);
}

const TABS = { paper: "Question paper", story: "What happened", selection: "Agent selection", disputes: "Disputes", flow: "Message flow", runtime: "Runtime log" };
const AROUND = new Set(["message_blocked", "agent_suspended", "agent_stopped", "agent_resumed", "network_stopped", "network_resumed", "join_refused"]);
let tab = "", picked = "", shownPaper = ""; // until a person picks a tab: the story during the work, then the paper
const choose = (name) => { picked = name; show(desk); };

function move(e) {
  const names = Object.keys(TABS).filter((name) => document.getElementById(`tab-${name}`)), step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
  if (!step) return;
  choose(names[(names.indexOf(tab) + step + names.length) % names.length]);
  document.getElementById(`tab-${tab}`).focus();
}

const TONE = { released: "ok", failed: "bad", recalled: "bad" };
const STATUS = { writing: "Drafting", checking: "In review", verifying: "Verifying", released: "Released", recalled: "Recalled", failed: "Not released" };

// An open request form hides the paper being made
export const closeForm = () => { asking = false; };

export function show(state) {
  desk = state;
  strike.show(state);
  const { paper } = state;
  box.form.hidden = Boolean(paper) && !asking;
  box.again.parentNode.hidden = !paper;
  box.title.hidden = box.pick.hidden = asking;
  box.track.hidden = box.desk.hidden = !paper || asking;
  box.again.textContent = asking ? "Close" : "New request";
  box.again.className = asking ? "plain" : "";
  box.ready.hidden = Boolean(paper);
  if (!paper) return render(box.ready, state.agents, () => ready(state.agents.filter((a) => a.online)));
  if (shownPaper !== paper.paper_id) [shownPaper, picked] = [paper.paper_id, ""];
  tab = picked || (["released", "failed", "recalled"].includes(paper.status) ? "paper" : "story");
  if (tab === "disputes" && !state.events.some((e) => e.paper_id === paper.paper_id && e.action === "discussion_turn")) tab = "story";
  render(box.pick, [state.papers, paper.paper_id], () => picker(state));
  const mine = state.events.filter((e) => e.paper_id === paper.paper_id);
  // Blocks and stops carry no paper, so take those that fell inside this run
  const during = (e) => !e.paper_id && e.origin === "live" && AROUND.has(e.action) && e.time >= paper.created && (!paper.released || e.time <= paper.released);
  const over = ["released", "failed"].includes(paper.status) && !state.agents.some((a) => a.working);
  const found = records(state.events.filter((e) => e.paper_id === paper.paper_id || during(e)), { calls: state.calls, live: !over });
  render(box.track, [paper, state.agents.map((a) => a.status), state.events.at(-1)?.seq], () => {
    const wrong = story.scenes(state).filter((s) => s.tone === "bad").length;
    return [el("ol", { class: "stages" }, stages(state).map(stage)),
      wrong ? el("button", { id: "trouble", type: "button", class: "quiet trouble", onclick: () => choose("story") }, `${plural(wrong, "problem")} along the way`) : ""];
  });
  render(box.title, [paper.school_class, paper.skills, paper.status], () => [
    el("h1", {}, `Class ${paper.school_class} Mathematics`), el("span", {}, topics(paper)), badge(TONE[paper.status] ?? "busy", STATUS[paper.status])]);
  const disputes = new Set(mine.filter((e) => e.action === "discussion_turn").map((e) => e.question_id)).size;
  render(box.tabs, [tab, disputes], () => Object.entries(TABS).filter(([name]) => name !== "disputes" || disputes).map(([name, text]) => el("button", { id: `tab-${name}`, type: "button", role: "tab",
    "aria-selected": String(tab === name), "aria-controls": `pane-${name}`, tabindex: tab === name ? undefined : "-1", onclick: () => choose(name), onkeydown: move },
  text, name === "disputes" && disputes ? el("span", {}, String(disputes)) : null)));
  for (const [name, pane] of Object.entries(box.panes)) pane.hidden = name !== tab;
  if (tab === "runtime") runtime.show(state, found);
  if (tab === "story") story.show(box.panes.story, state);
  if (tab === "flow") activity.show(box.activity, state);
  if (tab === "selection") render(box.panes.selection, selection.decisions(mine).map((e) => e.seq), () => selection.show(mine, state));
  if (tab === "disputes") {
    const numbers = Object.fromEntries(paper.questions.map((q) => [q.question_id, `Question ${q.position}`]));
    render(box.panes.disputes, mine.filter((e) => e.action.startsWith("discussion")).map((e) => e.seq), () =>
      talks(mine, state.names, numbers) ?? el("p", { class: "empty" }, "None. The setter and solvers agreed on every answer."));
  }
  if (!open) render(box.sheet, [paper, spot, checks(state), state.agents.map((a) => a.status)], () => sheet(state));
  lastStatus[paper.paper_id] = paper.status;
}

const ready = (agents) => [el("h2", {}, "Agents online"), agents.length
  ? table(["Agent", "Role", "Owner", "Score"], agents.map((a) => [
    agentLink(a.agent_id, {}, a.claim.name), role(a.claim.role), a.owner, String(a.proven.score)]))
  : el("p", { class: "empty" }, "None. Start the server with --with-agents.")];

const topics = (paper) => paper.skills.length === SKILLS.length ? "All skills" : sentence(listed(paper.skills));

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
  const answers = q.solver_answer ? `Key ${q.answer}. Solver ${q.solver_answer}` : `Key ${q.answer}. Not solved yet`;
  return el("li", { class: `q ${q.status}${open === q.question_id ? " open" : ""}` },
    mark(q.status, extra),
    el("button", { id: `q-${q.question_id}`, class: "ask", type: "button",
      "aria-pressed": String(open === q.question_id), onclick: () => openHistory(q) },
      el("span", { class: "no" }, `${q.position}.`), el("span", { class: "text" }, q.text)),
    el("span", { class: "marks" }, `[${q.marks}]`),
    q.status === "approved" && !q.note ? null // the line at the top speaks for these
      : el("p", { class: "key" }, answers, q.note && q.note !== "disputed" ? el("span", { class: "note" }, q.note) : null));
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
      onclick: () => busy || startSpotCheck(paper.paper_id) }, busy ? "Verifying" : checked ? "Verify again" : "Verify now"),
    el("p", {}, busy ? "An outside solver is working on it."
      : checked ? `${last.agent_id ? `Checked again by ${names[last.agent_id] ?? last.agent_id}, who had no part in it. ` : ""}${checkText(last.reason)}.`
        : "Not verified yet. Waiting for a free outside solver."),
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
  return [el("label", { for: "pick", class: "sr" }, "Paper"),
    el("select", { id: "pick", onchange: (e) => { open = ""; choosePaper(e.target.value); } },
      papers.map((p) => el("option", { value: p.paper_id, selected: p.paper_id === paper.paper_id },
        `Class ${p.school_class}, ${clock(p.created)}, ${p.status}`)))];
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
  const last = log.findLast((e) => e.action === "spot_check");
  const check = last && !last.reason.startsWith("Not finished");
  const outsider = log.findLast((e) => e.action === "hired" && e.data.purpose);
  const over = paper.status === "failed";
  const out = paper.status === "released";
  const only = (id) => id ? [id] : [];
  // The latest solver hired for each part. A paper that was not split has one part
  const parts = Object.values(Object.fromEntries(log.filter((e) => e.action === "hired" && e.data.role === "solver" && !e.data.purpose)
    .map((e) => [e.data.part?.join() ?? "", e.agent_id])));
  const cheat = (id) => paper.status === "recalled" && agents.find((a) => a.agent_id === id)?.status === "suspended";
  const partner = (id, done, doing) => done ? "done" : id && doing && !missing ? "busy" : "wait";
  const list = [
    { title: "Write", who: only(paper.team.setter), tone: missing ? "busy" : "done",
      now: missing ? (n ? "Rewriting" : "Writing") : plural(n, "question") },
    { title: "Solve without the key", who: parts.length > 1 ? [...new Set(parts)] : only(paper.team.solver), tone: partner(paper.team.solver, allSolved, true),
      now: allSolved ? `${n} solved` : missing || !paper.team.solver ? "Not started" : "Solving" },
    { title: "Check the syllabus", who: only(paper.team.syllabus), tone: partner(paper.team.syllabus, suits, true),
      now: suits ? `Suits Class ${paper.school_class}` : missing || !paper.team.syllabus ? "Not started" : "Checking" },
    { title: "Verify from outside", who: only(outsider?.agent_id),
      tone: paper.status === "verifying" || held ? "busy" : out && check ? "done" : "wait",
      now: held ? "An answer is in doubt" : paper.status === "verifying" ? (outsider ? "Solving again" : "Waiting for a verifier") : out ? (check ? "Every key confirmed" : last ? "Not verified yet" : "Queued") : paper.status === "recalled" ? "After the rewrite" : "Not started" },
    { title: "Release", who: [], tone: out && !held ? "done" : over || paper.status === "recalled" ? "bad" : "wait",
      now: over ? "Not released" : paper.status === "recalled" ? "Recalled" : held && out ? "In doubt" : out ? "Approved" : "Not yet" },
  ];
  list.slice(0, 3).forEach((s, i) => {
    if (cheat(paper.team[["setter", "solver", "syllabus"][i]])) Object.assign(s, { tone: "bad", now: "Caught cheating" });
  });
  const hired = (role, spot) => log.findLast((e) => e.action === "hired" && e.data.role === role && Boolean(e.data.purpose) === spot && e.data.candidates);
  [["setter"], ["solver"], ["syllabus"], ["solver", true]].forEach(([role, spot = false], i) => {
    const hire = hired(role, spot);
    if (hire) Object.assign(list[i], { hire: hire.seq, by: `Hired by ${hire.data.by === "human" ? "the network" : names[hire.data.by] ?? "the setter"}` });
  });
  return over ? list.map((s) => s.tone === "busy" ? { ...s, tone: "wait", now: "Not finished" } : s) : list;
}

const SIGNS = { done: "M5 10.5 L8.5 14 L15 6.5", bad: "M6 6 L14 14 M14 6 L6 14" };
// Who does each step. A finished step says who hired the agent; any other says where the work stands.
const stage = ({ title, who, now, tone, hire, by }) => el("li", { class: tone },
  el("h2", {}, svg("svg", { viewBox: "0 0 20 20", "aria-hidden": "true" }, svg("circle", { cx: 10, cy: 10, r: 9 }),
    ...(SIGNS[tone] ? [svg("path", { d: SIGNS[tone] })] : [])), title),
  who.length ? el("p", { class: "who" }, who.flatMap((id, i) => [i ? " and " : "", agentLink(id, desk.names)])) : null,
  tone === "done" && by ? null : el("p", { class: "now" }, now),
  by && tone !== "wait" ? el("p", { class: "by" }, el("span", { tabindex: "0", "data-decision": String(hire) }, by)) : null);

function sheet(state) {
  const { paper } = state;
  const live = paper.questions.filter((q) => q.status !== "replaced");
  const total = live.reduce((sum, q) => sum + q.marks, 0);
  const again = new Set(checks(state).filter((e) => e.action === "question_reinstated").map((e) => e.question_id));
  const redone = new Set(paper.questions.filter((q) => q.status === "replaced").map((q) => q.position));
  const extra = (q) => q.status !== "approved" ? ""
    : redone.has(q.position) ? "Rewritten" : again.has(q.question_id) ? "Checked again" : "";
  const agreed = live.length === paper.count && live.every((q) => q.status === "approved" && q.solver_answer);
  return [
    spotCheck(state),
    el("article", { class: "sheet" },
      stamp(paper),
      el("header", {},
        el("h2", {}, `Class ${paper.school_class} Mathematics`),
        el("p", {}, `${paper.count} questions${live.length ? `, ${total} marks` : ""}`),
        agreed ? el("p", { class: "agreed" }, "Whoever solved it never saw the key, and every answer matched.") : null),
      live.length ? null : el("p", { class: "waiting" }, paper.status === "failed"
        ? "This paper could not be finished, so it was not released." : `Drafting ${plural(paper.count, "question")}.`),
      slip(state),
      el("ol", { class: "questions" }, paper.questions.map((q) => question(q, extra(q))))),
  ].filter(Boolean);
}

async function openHistory(q) {
  open = q.question_id;
  show(desk);
  const side = (data, ...children) => render(box.sheet, data, () => [
    el("div", { class: "history panel" }, el("div", { class: "row" }, el("h2", {}, `Question ${q.position}`),
      el("button", { id: "close-history", class: "quiet", type: "button", onclick: closeHistory }, "Back to the paper")),
      el("p", { class: "text" }, q.text), ...children)]);
  side([q.question_id, "loading"], el("p", { class: "empty" }, "Loading."));
  box.sheet.focus();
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
const ROUTINE = new Set(["message_accepted", "job_accepted", "shortlisted", "job_passed", "job_posted", "applied", "passed_over"]);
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
const purpose = (version) => PURPOSE[version.replace(/(\+brief)?-[^-]*$/, "")] ?? version;

function historyOf({ question: q, events, ai_calls: calls }) {
  return [
    el("dl", { class: "facts" },
      el("dt", {}, "Formula"), el("dd", {}, q.formula),
      el("dt", {}, "Setter's answer"), el("dd", {}, q.answer),
      el("dt", {}, "Solver's answer"), el("dd", {}, q.solver_answer || "None yet")),
    entries(events.filter((e) => !ROUTINE.has(e.action) && e.data.kind !== "model"), desk.names, tell),
    el("h3", {}, "Model calls, as reported by the agents"),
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
