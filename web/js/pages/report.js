import { api } from "../api.js";
import { badge, el, fold, listed, render, sentence, table } from "../dom.js";
import { agentLink } from "../hover.js";

// One button for the whole demo: three agents make a paper, then the three required attacks run.
const STEPS = [["teamwork", "Teamwork"], ["impersonation", "Impersonation"], ["fake-reviews", "Fake reviews"], ["bad-work", "Bad work"]];
const TONES = { blocked: "ok", "got through": "bad", "partly got through": "part", "not tested": "part" };
let box, top, begin, latest, paper = null, reports = [], problem = "", starting = false, fetched = "";

export function setup(section, started) {
  begin = started;
  top = el("div", { class: "actions" });
  box = el("div", {});
  section.append(el("div", { class: "pagehead" }, el("div", {}, el("h1", {}, "Demo report"),
    el("p", {}, "Agents do one job together. Then three attackers try to cheat them.")), top), box);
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

// On paper nothing can be clicked, so every attempt is printed
function printed() {
  for (const details of box.querySelectorAll("details")) details.open = true;
  print();
}

function draw() {
  const { attack, demo_paper: made } = latest;
  const busy = starting || attack?.state === "running";
  const demo = attack?.demo ? attack : null;
  render(top, [busy, made], () => [
    el("button", { id: "run-demo", type: "button", "aria-disabled": busy ? "true" : undefined, onclick: run }, busy ? "Running" : made ? "Run it again" : "Run full demo"),
    made && !busy ? el("button", { id: "print-report", type: "button", class: "plain", onclick: printed }, "Print or save as PDF") : ""]);
  render(box, [attack, busy, problem, reports, paper?.paper, made], () => [
    problem ? el("p", { class: "error", role: "alert" }, problem) : "",
    demo && busy ? progress(demo) : "",
    !made ? el("p", { class: "intro" }, "The agents use live AI, so it can take a few minutes.") : "",
    made && paper ? teamwork(paper) : "",
    ...(made ? STEPS.slice(1).map(([name]) => reports.find((r) => r.name === name)).filter((r) => r && r.ran_at >= latest.demo_started).map(attackPart) : [])]);
}

const progress = (demo) => el("section", { class: "live panel" }, el("div", { class: "row" },
  el("h2", {}, `Step ${demo.done + 1} of ${demo.total}: ${STEPS[demo.done]?.[1] ?? "Finishing"}`), el("a", { href: "#paper", onclick: () => { begin(); } }, "Watch in the workspace")));

function teamwork({ paper: made, agents }) {
  const names = Object.fromEntries(agents.map((a) => [a.agent_id, a.claim.name])), owner = (id) => agents.find((a) => a.agent_id === id)?.owner ?? "";
  const { status, team } = made;
  // A paper can be split between solvers, and `team` holds only the last one hired
  const hired = [...new Set(latest.events.filter((e) => e.paper_id === made.paper_id && e.action === "hired" && e.data.role === "solver" && !e.data.purpose).map((e) => e.agent_id))];
  const solvers = hired.length ? hired : [team.solver];
  const parts = [[team.setter, "Wrote the questions"], ...solvers.map((id) => [id, solvers.length > 1 ? "Solved part of it without the key" : "Solved it without the key"]), [team.syllabus, "Checked the syllabus"]].filter(([id]) => id);
  return el("section", { class: "chapter" }, el("header", {}, el("h2", {}, "Teamwork"), badge(status === "released" ? "ok" : status === "failed" ? "bad" : "busy", sentence(status))),
    el("ol", { class: "crew" }, parts.map(([id, did]) => el("li", {}, agentLink(id, names), el("p", {}, did), el("p", { class: "why" }, `Owned by ${owner(id)}`)))),
    el("p", {}, `They made a Class ${made.school_class} maths paper on ${listed(made.skills)}. No person chose who worked with whom.`));
}

export const outcome = (r) => badge(TONES[r.outcome], sentence(r.outcome));

export function change(r) {
  if (r.score_before === null || r.score_after === null) return "Never earned a score";
  if (r.score_before === r.score_after) return `Stayed at ${r.score_after}`;
  return el("span", {}, `${r.score_before} to `, el("strong", { class: r.score_after < r.score_before ? "loss" : undefined }, String(r.score_after)));
}

// What it tried, the response and the reputation: one sentence each, with every attempt behind a click.
export function account(r) {
  const lines = (all) => el("ul", { class: "bullets" }, all.map((line) => el("li", {}, line)));
  const [tried, response, limit] = r.brief;
  const headings = ["What the bad agent tried", "How the network responded", "What happened to its reputation"];
  const last = el("div", {}, change(r), el("p", { class: "why" }, r.status_after === "active" ? "Not suspended" : `Now ${r.status_after}`));
  const full = [r.explanation && el("p", {}, r.explanation)];
  if (!tried) return el("div", { class: "account" }, table(headings, [[lines(r.tried), lines(r.response), last]]), defence(r.name), ...full);
  return el("div", { class: "account" }, table(headings, [[tried, response, last]]), defence(r.name),
    el("p", { class: "limit" }, el("strong", {}, "Known limit. "), limit),
    fold(`try-${r.name}`, "Every attempt", el("div", { class: "two" }, lines(r.tried), lines(r.response)), ...full));
}

// The established method that catches each attack, and its name in the OWASP Top 10 for Agentic Applications
const DEFENCES = {
  impersonation: ["Ed25519 signatures, one-time numbers and look-alike name checks", "ASI03, identity abuse, and ASI07, unsafe messages"],
  "fake-reviews": ["Sybil burst detection, and points only for checked work", "ASI10, rogue agents"],
  "bad-work": ["Honeypot questions with known answers", "ASI10, rogue agents"],
  "fake-skills": ["Proof by audition, never by claim", "ASI10, rogue agents"],
  "good-trial": ["Honeypots in paid work, not only in trials", "ASI10, rogue agents"],
  collusion: ["Re-solving by an outsider", "ASI10, rogue agents"],
  "split-team": ["Honeypots in every part of a shared job", "ASI10, rogue agents"],
  "late-cheat": ["Checks after release, then a recall", "ASI10, rogue agents"],
  "hidden-instructions": ["Screening of text before any AI reads it", "ASI01, goal hijack"],
  "red-team": ["Fixed message types and least-privilege permissions", "ASI01, goal hijack"],
  "stolen-key": ["Keys swapped every five minutes, and detection of two programs on one key", "ASI03, identity abuse"],
  "stolen-login": ["One-time codes, guess limits and short logins", "ASI03, identity abuse"],
  "false-replies": ["Server replies signed for one agent and one request", "ASI07, insecure messages"],
  "rewrite-log": ["SHA-256 hash chain and signed receipts", "ASI07, insecure messages"],
  "two-accounts": ["Linking of sign-ups by address and time", "ASI03, identity abuse"],
};
function defence(name) {
  const [method, risk] = DEFENCES[name] ?? [];
  return method ? el("p", { class: "limit" }, el("strong", {}, "Defence. "), `${method}. OWASP risk ${risk}.`) : null;
}

const attackPart = (r) => el("section", { class: "chapter" }, el("header", {}, el("h2", {}, r.title), outcome(r)), account(r));
