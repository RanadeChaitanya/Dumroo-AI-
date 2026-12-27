import { api } from "./api.js";
import { el, plural, render, sentence, svg, table, words } from "./dom.js";

let box, network, logBox;

export function setup(section) {
  network = el("section", { class: "network" });
  logBox = el("section", { class: "network" });
  box = el("div", { class: "evals" });
  section.append(el("h1", {}, "Evidence"),
    el("p", { class: "lead" }, "Each target was set before the first run. Misses are shown the same way as passes."),
    box, network, logBox);
}

export async function show(state, id, entered) {
  render(network, state.counts, () => [el("h2", {}, "This network so far"),
    el("div", { class: "two" }, tally("Jobs", state.counts.jobs), tally("Blocked messages", state.counts.blocked))]);
  if (!entered) return;
  api.log().then((log) => render(logBox, log, () => [el("h2", {}, "Activity log"),
    el("p", { class: log.first_bad ? "error" : "" }, log.first_bad ? `Event ${log.first_bad} was changed or removed after it was written.`
      : `All ${plural(log.events, "event")} are as they were written.`),
    log.newest ? el("p", { class: "hint" }, `Newest link ${log.newest.slice(0, 16)}. Keep a copy elsewhere: rewriting the whole log would change it.`) : null]),
    (error) => render(logBox, error.message, () => el("p", { class: "error" }, error.message)));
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

// For results measured against a theory: a bar for what happened, a line for what was expected.
function chart(rows) {
  if (!rows.length || !rows.every((r) => Number.isFinite(parseFloat(r.measured)) && Number.isFinite(parseFloat(r.theory)))) return null;
  const about = Object.keys(rows[0]).filter((k) => !["caught", "measured", "theory"].includes(k));
  const share = (value) => Math.min(100, parseFloat(value));
  return el("figure", { class: "chart" },
    el("figcaption", {}, el("span", { class: "bar-key" }, "Measured"), el("span", { class: "line-key" }, "Expected from theory")),
    el("ul", {}, rows.map((row) => el("li", {},
      el("span", {}, sentence(about.map((k) => `${words(k)} ${row[k]}`).join(", "))),
      svg("svg", { viewBox: "0 0 100 10", preserveAspectRatio: "none", "aria-hidden": "true" },
        svg("rect", { class: "track", width: 100, height: 10 }),
        svg("rect", { class: "bar", y: 2, width: share(row.measured), height: 6 }),
        svg("line", { x1: share(row.theory), x2: share(row.theory), y1: 0, y2: 10 })),
      el("span", { class: "value" }, String(row.measured), el("span", { class: "sr" }, `, expected ${row.theory}`))))));
}

function list(evals) {
  const met = evals.filter((e) => e.met).length;
  return [el("p", { class: "summary" }, `${met} of ${plural(evals.length, "target")} met.`),
    ...evals.map((e) => el("section", { class: `eval ${e.met ? "met" : "missed"}` },
      el("p", { class: "verdict" }, e.met ? "Met" : "Missed"),
      el("div", {}, el("h2", {}, e.question),
        el("dl", { class: "facts" }, el("dt", {}, "Target"), el("dd", {}, e.target),
          el("dt", {}, "Measured"), el("dd", {}, e.measured)),
        chart(e.details),
        e.note ? el("p", {}, e.note) : null,
        e.details.length ? el("details", {}, el("summary", {}, `Show ${plural(e.details.length, "result")}`),
          table(Object.keys(e.details[0]).map((k) => sentence(words(k))),
            e.details.map((row) => Object.keys(e.details[0]).map((k) => String(row[k] ?? ""))))) : null,
        el("p", { class: "hint" }, `Seed ${e.seed ?? "not used"}, commit ${e.commit}, run on ${new Date(e.ran_at).toLocaleString("en-IN")}.`))))];
}
