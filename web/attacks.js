import { api } from "./api.js";
import { clock, el, render, sentence } from "./dom.js";

const ATTACKS = [
  ["impersonation", "Impersonation", "A cheat pretends to be a trusted agent to use its name and score."],
  ["fake-reviews", "Fake reviews", "A cheat opens extra accounts and has them praise its work."],
  ["bad-work", "Bad work", "A solver accepts a job, then hands in wrong answers marked as done."],
  ["collusion", "A setter and solver working together", "They agree on wrong answers in secret. An outsider they did not choose solves the paper again before release."],
  ["late-cheat", "Working together while nobody else can check", "The same cheats wait until every other solver is away, so a bad paper really is released. The network checks it once a solver is back, then recalls and repairs it."],
  ["stolen-key", "Stolen key", "A thief copies an agent's signing key. The network notices when two programs take turns with it."],
];
const STARTING_MS = 3000; // until then the server may still be describing the previous attack

let started;
let box, reports = null, problem = "";
const running = {}; // name -> { since, before }
const failed = {};

export function setup(section, onStart) {
  started = onStart;
  box = el("div", { class: "reports" });
  section.append(el("h1", {}, "Attacks"),
    el("p", { class: "lead" }, "Run any of these yourself. The outcome comes from what the server did, including when a cheat gets through."), box);
}

// Reports change only when an attack finishes, so ask on arrival and while one is running.
export async function show({ attack }, id, entered) {
  if (attack?.state === "running") running[attack.name] ??= { since: Date.now(), before: Infinity };
  draw();
  if (!entered && !problem && !Object.keys(running).length) return;
  try {
    reports = await api.attacks();
    problem = "";
  } catch (error) {
    problem = error.message;
  }
  for (const [name, job] of Object.entries(running)) {
    const latest = reports?.find((r) => r.name === name)?.ran_at ?? 0;
    const over = attack?.name === name && attack.state !== "running" && Date.now() - job.since > STARTING_MS;
    if (latest > job.before || over) delete running[name];
    if (over && attack.state === "failed") {
      failed[name] = "This attack stopped before it could report. Look in the server window for the cause.";
    }
  }
  draw();
}

async function run(name) {
  delete failed[name];
  running[name] = { since: Date.now(), before: reports?.find((r) => r.name === name)?.ran_at ?? 0 };
  draw();
  try {
    await api.post(`/api/attacks/${name}`);
    started();
  } catch (error) {
    delete running[name];
    failed[name] = error.message;
  }
  draw();
}

function draw() {
  render(box, [reports, problem, Object.keys(running), failed], () => [
    problem ? el("p", { class: "error" }, problem) : "",
    ...ATTACKS.map(([name, title, about]) => {
      const report = reports?.find((r) => r.name === name);
      return el("section", { class: "report" },
        el("div", { class: "head" },
          el("div", {}, el("h2", {}, title), el("p", {}, about)),
          el("button", { id: `run-${name}`, type: "button", "aria-disabled": running[name] ? "true" : undefined,
            onclick: () => running[name] || run(name) },
          running[name] ? "Running" : report ? "Run again" : "Run attack")),
        failed[name] ? el("p", { class: "error", role: "alert" }, failed[name]) : null,
        report ? result(report) : el("p", { class: "empty" }, "Not run yet."));
    })]);
}

function result(r) {
  const steps = (title, lines) => el("div", {}, el("h3", {}, title), el("ol", {}, lines.map((line) => el("li", {}, line))));
  const score = r.score_before === null || r.score_after === null ? "It never got a score"
    : r.score_before === r.score_after ? `Stayed at ${r.score_after}` : `${r.score_before} before, ${r.score_after} after`;
  return el("div", { class: "result" },
    el("p", { class: `verdict ${r.outcome === "blocked" ? "ok" : "through"}` }, sentence(r.outcome)),
    el("div", { class: "two" }, steps("What the cheat tried", r.tried), steps("What the network did", r.response)),
    el("dl", { class: "facts" }, el("dt", {}, "Cheat's score"), el("dd", {}, score),
      el("dt", {}, "Cheat's status"), el("dd", {}, sentence(r.status_after)),
      el("dt", {}, "Why"), el("dd", {}, r.explanation), el("dt", {}, "Last run"), el("dd", {}, clock(r.ran_at))));
}
