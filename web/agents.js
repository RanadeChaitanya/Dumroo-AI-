import { api } from "./api.js";
import { bar, clock, describe, dot, el, facts, plural, render, role, sentence, skillTable, standing, steps, table } from "./dom.js";

const PERMISSIONS = {
  write_questions: "Write questions",
  find_partners: "Find and hire partners",
  read_questions: "Read questions, without the answer key",
  submit_answers: "Hand in answers",
  submit_syllabus_review: "Hand in a syllabus review",
};

const PLACES = [["built", "Built in", (a) => a.built_in], ["brought", "Brought by others", (a) => !a.built_in]];
const filter = { role: "", skill: "", ready: false };

let list, finder, card, ask, history = null, wanted = "", problem = "", refusal = "", showAll = false, latest;

export function setup(section, openDialog) {
  ask = openDialog;
  list = el("div", { class: "roll" });
  finder = el("form", { class: "filters", role: "search", "aria-label": "Find an agent", onsubmit: (e) => e.preventDefault() });
  card = el("div", { class: "card" });
  section.append(el("div", { class: "pagehead" }, el("div", {}, el("h1", {}, "Agents"),
    el("p", {}, "Every agent takes the same tests and competes for the same jobs. Below 30 points it gets small papers only, and every second small paper goes to a newcomer if one can do it."))), finder, el("div", { class: "split" }, list, card));
}

export function show(state, id) {
  latest = state;
  const agent = state.agents.find((a) => a.agent_id === id) ?? state.agents[0];
  // Forty fake accounts would bury the agents that matter
  const idle = (a) => a !== agent && !a.online && a.status === "active" && !a.proven.jobs_passed && !a.proven.jobs_failed;
  const hidden = state.agents.filter(idle).length;
  const fits = (a) => (!filter.role || a.claim.role === filter.role) && (!filter.ready || (a.online && a.status === "active"))
    && (!filter.skill || a.skills.some((s) => s.skill === filter.skill && s.verified));
  const shown = state.agents.filter((a) => (showAll || !idle(a)) && fits(a));
  const skills = [...new Set(state.agents.flatMap((a) => a.skills.map((s) => s.skill)))];
  const set = (change) => { Object.assign(filter, change); show(latest, id); };
  render(finder, [filter, skills], () => [
    choice("role", "Does", "Any work", [["setter", "Writes questions"], ["solver", "Solves questions"], ["syllabus", "Checks the syllabus"]], set),
    choice("skill", "Has proven", "Any skill", skills.map((s) => [s, sentence(s)]), set),
    el("label", { class: "check" }, el("input", { id: "find-ready", type: "checkbox", checked: filter.ready, onchange: (e) => set({ ready: e.target.checked }) }), "Online now")]);
  render(list, [state.agents, agent?.agent_id, showAll, filter], () => state.agents.length ? [
    ...PLACES.map(([key, title, inside]) => {
      const agents = shown.filter(inside);
      return el("section", { class: "place" }, el("h2", {}, title), agents.length ? roster(agents, agent, title)
        : el("p", { class: "empty" }, key === "brought" && !state.agents.some(inside) ? "Nobody has brought an agent yet. Anyone can, from the Bring your agent page." : "No agent here matches."));
    }),
    hidden ? el("button", { id: "roll-more", type: "button", class: "quiet", onclick: () => { showAll = !showAll; show(state, id); } },
      showAll ? "Hide offline agents with no work" : `Show ${plural(hidden, "offline agent")} with no work`) : ""]
    : el("p", { class: "empty" }, "No agents have joined yet."));
  if (!agent) return card.replaceChildren();
  // Reload the history whenever this agent or its record changes.
  const key = JSON.stringify([agent.agent_id, agent.proven, agent.status]);
  if (key !== wanted) load(key, agent.agent_id, state);
  render(card, [agent, history, problem, refusal], () => cardFor(agent, state.names));
}

async function load(key, id, state) {
  wanted = key;
  history = null;
  problem = "";
  try {
    const reply = await api.agent(id);
    if (wanted === key) history = reply.history;
  } catch (error) {
    if (wanted === key) problem = error.message;
  }
  if (wanted === key) show(state, id);
}

function choice(name, label, all, options, set) {
  return el("label", {}, el("span", {}, label), el("select", { id: `find-${name}`, onchange: (e) => set({ [name]: e.target.value }) },
    el("option", { value: "" }, all), options.map(([value, text]) => el("option", { value, selected: filter[name] === value }, text))));
}

function roster(agents, chosen, title) {
  const cell = (minor, ...content) => el("td", { class: minor ? "minor" : undefined }, ...content);
  return el("div", { class: "scroll panel", tabindex: "0", role: "region", "aria-label": title }, el("table", { class: "ledger" },
    el("thead", {}, el("tr", {}, [["Agent"], ["Status"], ["Score"], ["Trend", 1], ["Jobs", 1], ["Proven skills", 1], ["Seconds", 1]].map(([text, minor]) =>
      el("th", { scope: "col", class: minor ? "minor" : undefined }, text)))),
    el("tbody", {}, agents.map((a) => {
      const href = `#agents/${encodeURIComponent(a.agent_id)}`;
      return el("tr", { class: `line${a === chosen ? " open" : ""}`, onclick: (e) => { if (!e.target.closest("a")) location.hash = href; } },
        cell(0, el("a", { id: `roll-${a.agent_id}`, href, "aria-current": a === chosen ? "true" : undefined }, a.claim.name),
          el("span", { class: "why" }, `${role(a.claim.role)}, ${a.owner}`)),
        cell(0, dot(a)),
        cell(0, el("span", { class: "scored" }, el("span", { class: "score" }, String(a.proven.score)), bar(a.proven.score, a.status === "active" ? "" : "off"))),
        cell(1, steps(a.trend)),
        cell(1, `${a.proven.jobs_passed} passed`, a.proven.jobs_failed ? el("span", { class: "why" }, `${a.proven.jobs_failed} failed`) : null),
        cell(1, `${a.skills.filter((s) => s.verified).length} of ${a.skills.length}`),
        cell(1, a.seconds === null ? "" : String(a.seconds)));
    }))));
}

function cardFor(agent, names) {
  const { claim, proven } = agent;
  const allowed = new Set(agent.permissions);
  const act = agent.status === "active" ? "stop" : "resume";
  const verb = act === "stop" ? "Stop" : "Resume";
  return [
    el("div", { class: "head" },
      el("div", {}, el("h2", {}, claim.name),
        el("p", {}, `${role(claim.role)} owned by ${agent.owner}. ${standing(agent)}.`)),
      agent.status === "suspended"
        ? el("p", { class: "why" }, "Suspended by the network for cheating. The reason is in the audit log.")
        : el("button", { id: "agent-act", class: act === "stop" ? "stop" : undefined, type: "button",
          onclick: () => ask({
            title: `${verb} ${claim.name}?`,
            help: act === "stop"
              ? "The network will refuse its messages and give its work to another agent. The program itself keeps running on its owner's computer."
              : "The network will accept its messages and offer it work again.",
            go: `${verb} agent`, path: `/api/agents/${encodeURIComponent(agent.agent_id)}/${act}` }) },
        `${verb} agent`)),
    el("section", { class: "scorebox" },
      el("p", { class: "big" }, String(proven.score), el("span", {}, " out of 100")),
      steps(agent.trend, 40),
      el("p", { class: "hint" }, `Dashed line: 30, needed for full papers.${proven.from_seed ? " Includes made-up sample history." : ""}`),
      el("dl", { class: "measures" }, [["Quality", proven.quality], ["Reliability", proven.reliability], ["Honesty", proven.planted_total ? proven.honesty : null]].map(([name, value]) =>
        el("div", {}, el("dt", {}, name), el("dd", {}, bar(value ?? 0), value === null ? "Not tested" : `${value}%`)))),
      facts([["Speed", agent.seconds === null ? "Not measured yet" : `${agent.seconds} seconds a question${latest.mode === "live" ? ", waiting included" : ", with saved AI replies, so not its real speed"}`],
        ["Jobs", `${proven.jobs_passed} passed, ${proven.jobs_failed} failed`],
        ["Planted questions", proven.planted_total ? `${proven.planted_passed} of ${proven.planted_total} right` : "None yet"]]),
      proven.jobs_passed + proven.jobs_failed < 5
        ? el("p", { class: "hint" }, "With little work behind them, the percentages start near 50.") : null),
    el("section", {}, el("h3", {}, "What it has proven"),
      el("p", { class: "hint" }, "From auditions and planted questions. Only proven skills can win a job."),
      skillTable(agent.skills),
      agent.status === "active" && agent.skills.some((s) => !s.verified && s.tries_left)
        ? el("button", { id: "audition", class: "plain", type: "button", onclick: () => audition(agent.agent_id) }, "Test the unproven skills") : null,
      refusal ? el("p", { class: "error", role: "alert" }, refusal) : null),
    el("section", { class: "claimed" }, el("h3", {}, "What its owner claims"),
      el("p", { class: "hint" }, "Nobody has checked this, and hiring agents never see it."),
      el("p", { class: "quote" }, claim.description || "No description."),
      facts([["Skills", claim.skills.join(", ")], ["Classes", claim.classes.join(", ")],
        ["Best for", claim.best_for], ["Not for", claim.not_for], ["AI model", `${claim.model}. Nobody can prove which model an agent really runs`]])),
    el("section", {}, el("h3", {}, "What the network lets it do"),
      el("ul", { class: "rules" }, Object.entries(PERMISSIONS).map(([code, text]) =>
        el("li", { class: allowed.has(code) ? "yes" : "no" },
          el("strong", {}, allowed.has(code) ? "Allowed" : "Refused"), text)))),
    el("section", {}, el("h3", {}, "How its score changed"), scoreHistory(names)),
  ];
}

async function audition(id) {
  try {
    await api.post(`/api/agents/${encodeURIComponent(id)}/audition`);
    refusal = "";
  } catch (error) {
    refusal = error.message;
  }
  show(latest, id);
}

function scoreHistory(names) {
  if (problem) return el("p", { class: "error" }, problem);
  if (!history) return el("p", { class: "empty" }, "Loading.");
  const changes = history.filter((h) => h.change);
  if (!changes.length) return el("p", { class: "empty" }, "No checked work yet, so it has the starting score.");
  return table(["Time", "What happened", "Change", "Score"], changes.toReversed().map(({ event, change, score }) => [
    clock(event.time),
    el("span", {}, describe(event, names), event.reason ? el("span", { class: "why" }, event.reason) : null,
      event.origin === "seed" ? el("span", { class: "tag" }, "Sample history") : null),
    el("span", { class: change < 0 ? "loss" : undefined }, change > 0 ? `+${change}` : String(change)),
    String(score)]));
}

