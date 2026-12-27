import { api } from "./api.js";
import { BAD, badge, clock, describe, el, facts, ledger, plural, render, sentence, together, toggler } from "./dom.js";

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
const TITLE = Object.fromEntries(ATTACKS);
const HEADINGS = [{ text: "Attack" }, { text: "Result" }, { text: "Cheat's score", minor: true }, { text: "Last run", minor: true }, { text: "Run" }];
const NOTABLE = new Set([...BAD, "agent_stopped", "question_held", "question_reinstated", "paper_released", "spot_check", "hired"]);

let started, box, live, top, latest;
let reports = null, problem = "", starting = false, fetched = "";
const open = new Set();
const toggle = toggler(open, draw);

export function setup(section, onStart) {
  started = onStart;
  top = el("div", { class: "actions" });
  live = el("div", { "aria-live": "polite" });
  box = el("div", {});
  section.append(el("div", { class: "pagehead" }, el("div", {}, el("h1", {}, "Attacks"),
    el("p", {}, "Each one starts a real cheating program on this network. Results come from the server, including when a cheat gets through.")), top), live, box);
}

const isRunning = () => starting || latest.attack?.state === "running";

// Reports change only when an attack ends, so ask again on arrival and after each one.
export async function show(state, id, entered) {
  latest = state;
  draw();
  const { attack } = state;
  const key = JSON.stringify([attack?.started, attack?.done, attack?.state]);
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
  render(top, busy, () => [button("run-main", "Run the main three", "main"), button("run-all", `Run all ${ATTACKS.length}`, "all", true), button("run-surprise", "Surprise attack", "surprise", true)]);
  const seen = attack ? together(latest.events.filter((e) => e.time >= attack.started && e.origin === "live" && NOTABLE.has(e.action))).slice(-6) : [];
  render(live, [attack, problem, starting, busy && seen], () => [
    problem ? el("p", { class: "error", role: "alert" }, problem) : "", attack ? banner(attack, seen) : ""]);
  render(box, [reports, busy, attack, [...open]], () => ledger("Attacks", HEADINGS, ATTACKS.map(row), open, toggle));
}

function banner(attack, seen) {
  if (attack.state !== "running") {
    if (attack.total > 1) {
      const got = attack.failed.length ? ` ${plural(attack.failed.length, "attack")} stopped before reporting.` : "";
      return el("p", { class: "banner" }, `All ${attack.total} have run.${got} Open a row to see what happened.`);
    }
    if (!attack.surprise) return "";
    return el("p", { class: "banner" }, `The surprise was: ${TITLE[attack.name]}. ${attack.failed.length ? "It stopped before reporting." : "Its report is open below."}`);
  }
  const title = attack.surprise ? "A cheat is loose. Which attack is it?"
    : `Running ${attack.total > 1 ? `${attack.done + 1} of ${attack.total}: ` : ""}${TITLE[attack.name]}`;
  return el("section", { class: "live panel" }, el("h2", {}, title),
    seen.length ? el("ol", {}, seen.toReversed().map((e) => el("li", { class: BAD.has(e.action) ? "bad" : undefined },
      el("time", {}, clock(e.time)), el("a", { href: `#log/${e.seq}` }, describe(e, latest.names)), el("span", { class: "why" }, e.reason))))
      : el("p", { class: "empty" }, "The network has not noticed anything yet."));
}

const TONES = { blocked: "ok", "got through": "bad", "partly got through": "part" };

function row([name, title, about]) {
  const { attack } = latest;
  const report = reports?.find((r) => r.name === name);
  const now = attack?.state === "running" && attack.name === name;
  const failed = attack?.failed.includes(name);
  const { score_before: before, score_after: after } = report ?? {};
  return {
    id: name,
    cells: [
      el("span", {}, el("strong", {}, title), el("span", { class: "why" }, about)),
      now ? badge("busy", "Running") : failed ? badge("bad", "Did not finish")
        : report ? badge(TONES[report.outcome], sentence(report.outcome)) : badge("off", "Not run"),
      !report ? "" : before === null || after === null ? "Never got one"
        : before === after ? `Stayed at ${after}` : el("span", {}, `${before} to `, el("strong", { class: after < before ? "loss" : undefined }, String(after))),
      report ? clock(report.ran_at) : "",
      button(`run-${name}`, report ? "Run again" : "Run", name, true),
    ],
    detail: () => failed ? el("p", { class: "error" }, "This attack stopped before it could report. Look in the server window for the cause.")
      : report ? result(report) : el("p", { class: "empty" }, "Run it to see what the cheat tries and how the network responds."),
  };
}

function result(r) {
  const list = (title, lines) => el("div", {}, el("h3", {}, title), el("ol", {}, lines.map((line) => el("li", {}, line))));
  return el("div", { class: "result" },
    el("div", { class: "two" }, list("What the cheat tried", r.tried), list("What the network did", r.response)),
    facts([["Cheat's status", sentence(r.status_after)], ["Why", r.explanation]]));
}
