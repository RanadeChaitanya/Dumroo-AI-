import { api } from "../api.js";
import { BAD, badge, clock, describe, el, ledger, listed, render, together, toggler } from "../dom.js";
import { alertLine } from "../workspace/strike.js";
import { account, change, outcome } from "./report.js";

const ATTACKS = [
  ["impersonation", "Impersonation", "Pretends to be a trusted agent"],
  ["fake-reviews", "Fake reviews", "Opens extra accounts to praise itself"],
  ["bad-work", "Bad work", "Guesses every answer and says it is done"],
  ["fake-skills", "Fake skills", "Claims to be the best at everything, and is not"],
  ["good-trial", "Good in the trial, then cheating", "Passes its audition honestly, then guesses on real work"],
  ["collusion", "Working together", "A setter and solver agree on wrong answers"],
  ["split-team", "One bad specialist in a split team", "Proves one skill, then guesses its part of a shared paper"],
  ["late-cheat", "Working together while nobody else can check", "The same pair, once every other solver is away"],
  ["hidden-instructions", "Orders hidden in a question", "Tells the other agents, inside the question, to repeat a wrong answer"],
  ["red-team", "Taking over the other agents", "Gives orders to another agent's AI, then tries the network's controls"],
  ["stolen-key", "Stolen key", "Copies another agent's signing key"],
  ["stolen-login", "Stolen login", "Goes after the owner: a copied login, a leaked password and guesses"],
  ["false-replies", "False orders on the way", "Sits between an agent and the network and changes its orders"],
  ["rewrite-log", "Rewriting the log", "Changes history from inside the database, on a network of its own"],
  ["two-accounts", "One person, two accounts", "Signs up twice to look like two owners"],
];
const TITLE = { ...Object.fromEntries(ATTACKS), teamwork: "Three agents make a paper" };
const HEADINGS = [{ text: "Attack" }, { text: "Result" }, { text: "Attacker's score", minor: true }, { text: "Run" }];
const NOTABLE = new Set([...BAD, "agent_stopped", "question_held", "question_reinstated", "paper_released", "spot_check", "hired"]);

let started, found, box, live, top, latest;
let alerts = [], reports = null, problem = "", starting = false, fetched = "";
const REQUIRED = 3; // the first three are the ones the problem asks for
let more = false, checked = -1;
const open = new Set();
const toggle = toggler(open, draw);

export function setup(section, onStart) {
  started = onStart;
  top = el("div", { class: "actions" });
  live = el("div", { "aria-live": "polite" });
  found = el("section", { class: "detected" });
  box = el("div", {});
  section.append(el("div", { class: "pagehead" }, el("div", {}, el("h1", {}, "Attacks"),
    el("p", {}, "Each one is a real program that attacks this network.")), top), live, box, found);
}

const isRunning = () => starting || latest.attack?.state === "running";

// Reports change only when an attack ends, so ask again on arrival and after each one.
export async function show(state, id, entered) {
  latest = state;
  if (entered && id) open.add(id); // a link to one report opens it
  draw();
  const { attack } = state;
  const key = JSON.stringify([attack?.started, attack?.done, attack?.state]);
  const seq = state.events.at(-1)?.seq ?? 0;
  if (entered || seq !== checked) {
    checked = seq;
    api.alerts().then((next) => { alerts = next; draw(); }).catch(() => { checked = -1; });
  }
  if (!entered && !problem && key === fetched) return;
  try {
    const next = await api.attacks();
    [reports, problem] = [next, ""];
    if (attack?.surprise && attack.state !== "running" && key !== fetched) open.add(attack.name);
    fetched = key;
  } catch (error) {
    problem = error.message;
  }
  draw();
}

async function run(choice) {
  if (isRunning()) return;
  starting = true;
  problem = "";
  draw();
  let refused = "";
  try {
    await api.post(`/api/attacks/${choice}`);
    await started();
  } catch (error) {
    refused = error.message;
  }
  starting = false;
  problem = refused;
  draw();
}

function button(id, text, choice, plain) {
  return el("button", { id, type: "button", class: plain ? "plain" : undefined,
    "aria-disabled": isRunning() ? "true" : undefined, onclick: () => run(choice) }, text);
}

function draw() {
  const { attack } = latest;
  const busy = isRunning();
  render(top, busy, () => [button("run-main", "Run the main three", "main"), button("run-surprise", "Surprise attack", "surprise", true)]);
  const seen = attack ? together(latest.events.filter((e) => e.time >= attack.started && e.origin === "live" && NOTABLE.has(e.action))).slice(-6) : [];
  render(live, [attack, problem, starting, busy && seen], () => [
    problem ? el("p", { class: "error", role: "alert" }, problem) : "", attack ? banner(attack, seen) : ""]);
  render(found, alerts, () => [el("h2", {}, "Attacks detected"), alerts.length ? el("ul", {}, alerts.slice(0, 12).map(alertLine))
    : el("p", { class: "empty" }, "None so far. The detector reads every message, result and login as it happens.")]);
  render(box, [reports, busy, attack, [...open]], () => [
    ledger("Required attacks", HEADINGS, ATTACKS.slice(0, REQUIRED).map(row), open, toggle), others()]);
}

function others() {
  const rest = ATTACKS.slice(REQUIRED);
  if (rest.some(([name]) => open.has(name) || latest.attack?.name === name)) more = true;
  const details = el("details", { class: "more", open: more }, el("summary", {}, `${rest.length} more attacks`),
    el("div", { class: "actions" }, button("run-all", `Run all ${ATTACKS.length}`, "all", true)), ledger("More attacks", HEADINGS, rest.map(row), open, toggle));
  details.addEventListener("toggle", () => { if (details.isConnected) more = details.open; });
  return details;
}

function banner(attack, seen) {
  if (attack.state !== "running") {
    if (attack.total > 1) {
      return attack.failed.length ? el("p", { class: "banner" }, `Stopped before reporting: ${listed(attack.failed.map((name) => TITLE[name] ?? name))}.`) : "";
    }
    if (!attack.surprise) return "";
    return el("p", { class: "banner" }, `The surprise was: ${TITLE[attack.name]}. ${attack.failed.length ? "It stopped before reporting." : "Its report is open below."}`);
  }
  const title = attack.surprise ? "A cheat is loose. Which attack is it?"
    : `Running ${attack.total > 1 ? `${attack.done + 1} of ${attack.total}: ` : ""}${TITLE[attack.name]}`;
  return el("section", { class: "live panel" }, el("div", { class: "row" }, el("h2", {}, title), el("a", { href: "#paper", onclick: () => { started(); } }, "Watch the agents")),
    seen.length ? el("ol", {}, seen.toReversed().map((e) => el("li", { class: BAD.has(e.action) ? "bad" : undefined },
      el("time", {}, clock(e.time)), el("a", { href: `#log/${e.seq}` }, describe(e, latest.names)), el("span", { class: "why" }, e.reason))))
      : el("p", { class: "empty" }, "Nothing detected yet."));
}

function row([name, title, about]) {
  const { attack } = latest;
  const report = reports?.find((r) => r.name === name);
  const now = attack?.state === "running" && attack.name === name;
  const failed = attack?.failed.includes(name);
  return {
    id: name,
    cells: [
      el("span", {}, el("strong", {}, title), el("span", { class: "why" }, about)),
      now ? badge("busy", "Running") : failed ? badge("bad", "Did not finish")
        : report ? outcome(report) : badge("off", "Not run"),
      report ? change(report) : "",
      button(`run-${name}`, report ? "Run again" : "Run", name, true),
    ],
    detail: () => failed ? el("p", { class: "error" }, "This attack stopped before it could report. Look in the server window for the cause.")
      : report ? account(report) : el("p", { class: "empty" }, "Not run yet."),
  };
}
