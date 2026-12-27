import { api } from "./api.js";
import { el, plural, render, sentence, table, words } from "./dom.js";

let box, network;

export function setup(section) {
  network = el("section", { class: "network" });
  box = el("div", { class: "evals" });
  section.append(el("h1", {}, "Evidence"),
    el("p", { class: "lead" }, "Each target was set before the first run. Misses are shown the same way as passes."),
    box, network);
}

export async function show(state, id, entered) {
  render(network, state.counts, () => [el("h2", {}, "This network so far"),
    el("div", { class: "two" }, tally("Jobs", state.counts.jobs), tally("Blocked messages", state.counts.blocked))]);
  if (!entered) return;
  let evals;
  try {
    evals = await api.evals();
  } catch (error) {
    return render(box, error.message, () => el("p", { class: "error" }, error.message));
  }
  render(box, evals, () => evals.length ? list(evals)
    : el("p", { class: "empty" }, "No results yet. Run python -m invigilator eval, then come back."));
}

function tally(title, counts) {
  const rows = Object.entries(counts);
  return el("div", {}, el("h3", {}, title), rows.length
    ? el("dl", { class: "facts" }, rows.flatMap(([name, n]) => [el("dt", {}, sentence(words(name))), el("dd", {}, String(n))]))
    : el("p", { class: "empty" }, "None yet."));
}

function list(evals) {
  const met = evals.filter((e) => e.met).length;
  return [el("p", { class: "summary" }, `${met} of ${plural(evals.length, "target")} met.`),
    ...evals.map((e) => el("section", { class: `eval ${e.met ? "met" : "missed"}` },
      el("p", { class: "verdict" }, e.met ? "Met" : "Missed"),
      el("div", {}, el("h2", {}, e.question),
        el("dl", { class: "facts" }, el("dt", {}, "Target"), el("dd", {}, e.target),
          el("dt", {}, "Measured"), el("dd", {}, e.measured)),
        e.note ? el("p", {}, e.note) : null,
        e.details.length ? el("details", {}, el("summary", {}, `Show ${plural(e.details.length, "result")}`),
          table(Object.keys(e.details[0]).map((k) => sentence(words(k))),
            e.details.map((row) => Object.keys(e.details[0]).map((k) => String(row[k] ?? "")))),
          el("p", { class: "hint" }, `Seed ${e.seed ?? "not used"}, commit ${e.commit}, run on ${new Date(e.ran_at).toLocaleString("en-IN")}.`)) : null)))];
}
