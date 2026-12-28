import { api } from "../api.js";
import { badge, el, facts, ledger, plural, render, sentence, svg, table, toggler, words } from "../dom.js";

const HEADINGS = [{ text: "Question" }, { text: "Measured", minor: true }, { text: "Result" }];
let box, evals = null;
const open = new Set();
const toggle = toggler(open, draw);

export function setup(section) {
  box = el("div", {});
  section.append(el("div", { class: "pagehead" }, el("div", {}, el("h1", {}, "Evaluation"),
    el("p", {}, "Targets were fixed before the first run. Misses stay on the page."))), box);
}

export async function show(state, id, entered) {
  if (!entered) return;
  try {
    evals = await api.evals();
  } catch (error) {
    return render(box, error.message, () => el("p", { class: "error" }, error.message));
  }
  draw();
}

function draw() {
  render(box, [evals, [...open]], () => evals.length ? [
    el("p", { class: "tally" }, el("strong", {}, `${evals.filter((e) => e.met).length} of ${evals.length}`), " targets met"),
    ledger("Evaluation results", HEADINGS, evals.map(row), open, toggle)]
    : el("p", { class: "empty" }, "No results yet. Run python -m invigilator eval, then come back."));
}

const brief = (measured) => measured.split(/[;.] /)[0]; // the first result; the rest is in the opened row
const row = (e) => ({
  id: e.id,
  cells: [el("strong", {}, e.question), brief(e.measured), badge(e.met ? "ok" : "bad", e.met ? "Met" : "Missed")],
  detail: () => el("div", { class: "result" },
    facts([["Target", e.target], ["Measured", e.measured]]),
    e.note ? el("p", {}, e.note) : null,
    chart(e.details),
    e.details.length ? el("details", {}, el("summary", {}, `Show ${plural(e.details.length, "result")}`),
      table(Object.keys(e.details[0]).map((k) => sentence(words(k))),
        e.details.map((r) => Object.keys(e.details[0]).map((k) => String(r[k] ?? ""))))) : null,
    el("p", { class: "hint" }, `Seed ${e.seed ?? "not used"}, commit ${e.commit}, run on ${new Date(e.ran_at).toLocaleString("en-IN")}.`)),
});

// For results measured against a theory: a bar for what happened, a line for what was expected.
function chart(rows) {
  if (!rows.length || !rows.every((r) => Number.isFinite(parseFloat(r.measured)) && Number.isFinite(parseFloat(r.theory)))) return null;
  const about = Object.keys(rows[0]).filter((k) => !["caught", "measured", "theory"].includes(k));
  const share = (value) => Math.min(100, parseFloat(value));
  return el("figure", { class: "chart" },
    el("figcaption", {}, el("span", { class: "bar-key" }, "Measured"), el("span", { class: "line-key" }, "Expected from theory")),
    el("ul", {}, rows.map((r) => el("li", {},
      el("span", {}, sentence(about.map((k) => `${words(k)} ${r[k]}`).join(", "))),
      svg("svg", { viewBox: "0 0 100 10", preserveAspectRatio: "none", "aria-hidden": "true" },
        svg("rect", { class: "track", width: 100, height: 10 }),
        svg("rect", { class: "bar", y: 2, width: share(r.measured), height: 6 }),
        svg("line", { x1: share(r.theory), x2: share(r.theory), y1: 0, y2: 10 })),
      el("span", { class: "value" }, String(r.measured), el("span", { class: "sr" }, `, expected ${r.theory}`))))));
}
