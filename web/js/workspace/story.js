import { bar, clock, el, listed, plural, render, sentence } from "../dom.js";
import { agentLink } from "../hover.js";
import { checkText } from "../records.js";

// What happened, told as scenes: who did what to whom, and why. The raw entries stay in the runtime log.
const JOB = { setter: () => "write the questions", solver: (part) => `solve ${part ? `the ${part} questions` : "every question"} without the answer key`, syllabus: () => "check them against the syllabus" };
const BUSY = { "Draft questions": "is writing the questions", "Rewrite questions": "is rewriting questions", "Solve questions": "is solving, without the key",
  "Review questions": "is checking the syllabus", "Compare candidates": "is weighing up who to hire", "Re-examine an answer": "is looking at an answer again" };
const TOOLS = { calculator: "worked out every sum again", "similarity scan": "looked for repeated questions", "syllabus lookup": "looked up the syllabus",
  "unit reader": "read the units", "formula library": "looked up the formulas", "unit check": "checked the units", "scope scan": "looked for anything beyond the class", readability: "checked that the wording is easy enough",
  "marks guide": "checked the marks", "work history review": "read the past jobs of everyone who applied" };
const QUESTION_FATES = { question_rejected: ["The network sent back", "bad"], question_held: ["Put on hold until someone else solves", "bad"],
  question_reinstated: ["Solved again and kept", ""], question_replaced: ["Withdrawn", ""] };

export function scenes({ paper, events, names, calls }) {
  const out = [], jobs = {}, applied = {}, latest = {};
  const seen = events.filter((e) => e.paper_id === paper.paper_id || (!e.paper_id && e.origin === "live" && e.time >= paper.created
    && (!paper.released || e.time <= paper.released + 2000) && ["agent_suspended", "agent_stopped", "network_stopped", "network_resumed"].includes(e.action)));
  const number = (e) => names[e.question_id]?.replace("Question ", "") ?? "";
  const add = (event, title, more = {}) => { const scene = { id: event.seq, time: event.time, who: [], title, ...more }; out.push(scene); return scene; };
  for (const e of seen) {
    const { action, data, agent_id: me } = e, job = jobs[e.job_id] ??= {};
    if (action === "paper_requested") add(e, `You asked for ${plural(data.count, "question")}`, { who: ["human"], text: `Class ${data.school_class}, on ${listed(data.skills ?? [])}.` });
    if (action === "applied") applied[me] = true;
    if (action === "agent_step" && data.kind === "tool") (latest[me] ??= []).push(data);
    if (action === "hired") {
      const by = data.by === "human" ? "" : data.by, field = (data.candidates ?? []).filter((c) => c.record).sort((a, b) => b.record.fit - a.record.fit);
      const part = data.part?.length ? listed(data.part) : "";
      Object.assign(job, { hired: true, purpose: data.purpose });
      add(e, [by ? names[by] : "The network", " hired ", names[me], data.purpose ? " to solve the finished paper again" : ` to ${JOB[data.role](part)}`],
        { who: by ? [by, me] : [me], text: `${e.reason.replace(/\.$/, "")}.`, field, winner: me, reasons: true });
      if (by) latest[by] = [];
    }
    if (action === "job_declined") add(e, [names[me], " turned the job down"], { who: [me], text: e.reason });
    if (action === "query_sent") add(e, [names[me], " asked ", data.to === "server" ? "the network" : names[data.to] ?? "the setter", data.about === "answer_unit" ? " which units to answer in" : " how many steps the working should have"], { who: [me, data.to], small: true });
    if (action === "result_received") {
      const role = data.role, n = data.items - (jobs[e.job_id].hidden ?? 0), checks = (latest[me] ?? []);
      latest[me] = [];
      job.scene = add(e, [names[me], role === "setter" ? ` wrote ${plural(n, "question")}` : role === "solver" ? ` handed in ${plural(data.items, "answer")}` : ` reviewed ${plural(data.items, "question")}`],
        { who: [me], checks, text: role === "setter" ? "Each one has an answer and a formula that proves it." : "" });
    }
    if (action === "planted_passed" && job.scene && !job.caught) { job.passed = (job.passed ?? 0) + 1; job.scene.text = `${job.passed === 1 ? "One was a hidden test" : `${job.passed} were hidden tests`} that only the network knew about. It passed.`; }
    if (action === "planted_failed" && job.scene) job.scene.text = "Some were hidden tests that only the network knew about.";
    if (action === "planted_failed") {
      if (job.caught) { job.caught.count += 1; job.caught.text = `${job.caught.count} of the questions were hidden tests. It got them wrong, so all of its work was thrown out.`; continue; }
      job.caught = add(e, [names[me], data.slip ? " got a hidden test wrong" : " was caught"], { who: [me], tone: "bad", count: 1, quote: data.text,
        text: "The network had hidden this question among the others and already knew the answer. It got it wrong, so all of its work was thrown out." });
    }
    if (action === "discussion_turn") add(e, [names[me], ` discussed the answer to question ${number(e)}`], { who: [me], text: `${sentence(e.reason)}.`, working: data.working });
    if (action === "discussion_closed") add(e, "The disagreement ended", { text: `${sentence(e.reason)}.` });
    if (QUESTION_FATES[action]) {
      const [say, tone] = QUESTION_FATES[action], last = out.at(-1);
      if (last?.fate === action && last.text === `${e.reason}.`) last.numbers.push(number(e));
      else if (last?.fate === action && !e.reason) last.numbers.push(number(e));
      else add(e, "", { fate: action, say, tone, numbers: [number(e)], text: e.reason ? `${e.reason}.` : "" });
      const scene = out.at(-1);
      const all = [...new Set(scene.numbers.filter(Boolean))].sort((a, b) => a - b);
      scene.title = `${scene.say} question${all.length === 1 ? "" : "s"} ${listed(all)}`;
    }
    if (action === "work_wrong" && !data.slip) add(e, [names[me], " lost points for wrong work"], { who: [me], tone: "bad", text: `${e.reason}.` });
    if (action === "job_abandoned") add(e, [names[me], " did not deliver"], { who: [me], tone: "bad", text: `${e.reason}. Someone else takes over.` });
    if (action === "agent_suspended") add(e, [names[me], " was suspended"], { who: [me], tone: "bad", text: `${e.reason}.` });
    if (action === "agent_stopped") add(e, [names[me], " was stopped"], { who: [me], tone: "bad", text: `${e.reason}.` });
    if (action === "network_stopped") add(e, "You stopped the whole network", { who: ["human"], tone: "bad", text: e.reason });
    if (action === "network_resumed") add(e, "You let the network carry on", { who: ["human"], text: e.reason });
    if (action === "spot_check" && !e.reason.startsWith("Not finished")) add(e, me ? [names[me], " solved it again, with no part in making it"] : "An outsider checked it", { who: me ? [me] : [], text: `${checkText(e.reason)}.`, tone: /^Disagrees with the key on [1-9]/.test(e.reason) ? "bad" : "" });
    if (action === "paper_recalled") add(e, "The released paper was recalled", { tone: "bad", text: `${e.reason}.` });
    if (action === "paper_released") add(e, "The paper was released", { tone: "good", text: (e.reason.includes("No outsider was free") ? "No outsider was free, so it will be checked as soon as one is." : "Every answer was confirmed by someone who had not seen the key.") });
    if (action === "paper_failed") add(e, "The paper was not released", { tone: "bad", text: `${e.reason}.` });
  }
  return out;
}

// What each agent is doing this second
function now({ paper, events, agents, names }) {
  if (["released", "failed", "recalled"].includes(paper.status)) return [];
  return agents.filter((a) => a.working).map((a) => {
    const step = events.findLast((e) => e.agent_id === a.agent_id && e.paper_id === paper.paper_id && (e.action === "agent_step" || e.action === "result_received"));
    return [a.agent_id, step?.action === "agent_step" && BUSY[step.data.name] || "is waiting for the others"];
  });
}

const face = (id, names) => el("span", { class: `face${id === "human" ? " you" : ""}`, "aria-hidden": "true" },
  id === "human" ? "You" : id === "server" ? "N" : (names[id] ?? "?").replace(/[^A-Z0-9]/g, "").slice(0, 2));

function contest(scene, names) {
  if (scene.field.length < 2) return null;
  return el("ul", { class: "contest" }, scene.field.map((c) => el("li", { class: c.agent_id === scene.winner ? "won" : "" },
    agentLink(c.agent_id, names, c.name), bar(c.record.fit, c.agent_id === scene.winner ? "" : "off"),
    el("span", {}, c.record.asked ? `${c.record.right} of ${c.record.asked} right on this work` : "No past jobs on this work"))));
}

function scene(s, names, fresh) {
  const title = [s.title].flat().map((part) => part);
  return el("li", { class: ["scene", s.tone, s.small && "small", fresh && "arrive"].filter(Boolean).join(" ") },
    el("div", { class: "faces" }, s.who.length ? s.who.flatMap((id, i) => [i ? el("span", { class: "to", "aria-hidden": "true" }) : null, face(id, names)]) : el("span", { class: "face net", "aria-hidden": "true" }, "N")),
    el("div", {}, el("h3", {}, title), s.text ? el("p", {}, s.text) : null,
      s.quote ? el("blockquote", {}, s.quote) : null, s.working ? el("code", {}, s.working) : null,
      s.checks?.length ? el("ul", { class: "checks" }, s.checks.map((c) => el("li", { class: c.flagged ? "flag" : "" }, `It ${TOOLS[c.name.toLowerCase()] ?? `used its ${c.name.toLowerCase()}`}${c.flagged ? `, and found ${plural(c.flagged, "problem")}` : ""}`))) : null,
      s.field ? contest(s, names) : null),
    el("time", {}, clock(s.time)));
}

const told = new Map();
export function show(box, state) {
  const all = scenes(state), doing = now(state), { names, paper } = state;
  render(box, [all, doing], () => {
    const known = told.get(paper.paper_id) ?? 0;
    told.set(paper.paper_id, all.length);
    return [doing.length ? el("ul", { class: "doing", "aria-live": "polite" }, doing.map(([id, what]) => el("li", {}, face(id, names), el("p", {}, el("strong", {}, names[id]), ` ${what}`)))) : "",
      el("ol", { class: "story" }, all.map((s, i) => scene(s, names, known && i >= known)))];
  });
}
