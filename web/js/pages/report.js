import { api } from "../api.js";
import { badge, clock, el, facts, listed, plural, render, sentence, table } from "../dom.js";
import { span } from "../records.js";

// One button for the whole demo: three agents make a paper, then the three required attacks run.
const STEPS = [["teamwork", "Teamwork"], ["impersonation", "Impersonation"], ["fake-reviews", "Fake reviews"], ["bad-work", "Bad work"]];
const TONES = { blocked: "ok", "got through": "bad", "partly got through": "part" };
let box, top, begin, latest, paper = null, reports = [], problem = "", starting = false, fetched = "";

export function setup(section, started) {
  begin = started;
  top = el("div", { class: "actions" });
  box = el("div", {});
  section.append(el("div", { class: "pagehead" }, el("div", {}, el("h1", {}, "Demo report"),
    el("p", {}, "Three agents complete one task, then the network faces the three required attacks.")), top), box);
}

export async function show(state, id, entered) {
  latest = state;
  draw();
  const { attack, demo_paper: made } = state;
  const key = JSON.stringify([attack?.started, attack?.done, attack?.state, made]);
  if (!entered && !problem && key === fetched) return;
  try {
    const [found, view] = await Promise.all([api.attacks(), made ? api.state(Number.MAX_SAFE_INTEGER, made) : null]);
    [reports, paper, problem, fetched] = [found, view, "", key];
  } catch (error) {
    problem = error.message;
  }
  draw();
}

async function run() {
  if (starting || latest.attack?.state === "running") return;
  starting = true;
  problem = "";
  draw();
  let refused = "";
  try {
    await api.post("/api/attacks/demo");
    await begin();
  } catch (error) {
    refused = error.message;
  }
  starting = false;
  problem = refused;
  draw();
}

function draw() {
  const { attack, demo_paper: made } = latest;
  const busy = starting || attack?.state === "running";
  const demo = attack?.demo ? attack : null;
  render(top, [busy, made], () => [
    el("button", { id: "run-demo", type: "button", "aria-disabled": busy ? "true" : undefined, onclick: run }, busy ? "Running" : made ? "Run it again" : "Run full demo"),
    made && !busy ? el("button", { id: "print-report", type: "button", class: "plain", onclick: () => print() }, "Print or save as PDF") : ""]);
  render(box, [attack, busy, problem, reports, paper?.paper, made], () => [
    problem ? el("p", { class: "error", role: "alert" }, problem) : "",
    demo && busy ? progress(demo) : "",
    !made ? el("p", { class: "panel intro" }, "Takes about a minute without an API key. Everything here is read from the network after it happens.") : "",
    made && paper ? teamwork(paper) : "",
    ...(made ? STEPS.slice(1).map(([name]) => reports.find((r) => r.name === name)).filter((r) => r && r.ran_at >= latest.demo_started).map(attackPart) : [])]);
}

const progress = (demo) => el("section", { class: "live panel" }, el("div", { class: "row" },
  el("h2", {}, `Step ${demo.done + 1} of ${demo.total}: ${STEPS[demo.done]?.[1] ?? "Finishing"}`), el("a", { href: "#paper" }, "Watch in the workspace")));

function teamwork({ paper: made, agents, calls }) {
  const { status, team } = made;
  const name = (id) => agents.find((a) => a.agent_id === id)?.claim.name ?? id;
  const approved = made.questions.filter((q) => q.status === "approved").length;
  return el("section", { class: "panel chapter" }, el("header", {}, el("h2", {}, "Teamwork"), badge(status === "released" ? "ok" : status === "failed" ? "bad" : "busy", sentence(status))),
    facts([
      ["Task", `A Class ${made.school_class} maths paper on ${listed(made.skills)}`],
      ["Agents", listed(["setter", "solver", "syllabus"].filter((r) => team[r]).map((r) => `${name(team[r])} (${{ setter: "wrote it", solver: "solved it blind", syllabus: "checked the syllabus" }[r]})`))],
      ["Result", `${approved} of ${plural(made.count, "question")} approved${made.released ? ` in ${span(made.released - made.created)}` : ""}, with ${plural(calls.length, "model call")}`],
      ["Who chose", "The agents. No person picked a partner"]]));
}

function attackPart(r) {
  const lines = (all) => el("ul", { class: "bullets" }, all.map((line) => el("li", {}, line)));
  const change = r.score_before === null || r.score_after === null ? "It never earned a score"
    : r.score_before === r.score_after ? `Stayed at ${r.score_after}` : `${r.score_before} to ${r.score_after}`;
  return el("section", { class: "panel chapter" }, el("header", {}, el("h2", {}, r.title), badge(TONES[r.outcome], sentence(r.outcome)), el("time", {}, clock(r.ran_at))),
    table(["What the bad agent tried", "How the network responded", "What happened to its reputation"],
      [[lines(r.tried), lines(r.response), el("span", {}, el("strong", {}, change), el("span", { class: "why" }, `Now ${r.status_after}`))]]),
    el("p", {}, r.explanation));
}
