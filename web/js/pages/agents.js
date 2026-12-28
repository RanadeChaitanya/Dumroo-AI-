import { api } from "../api.js";
import { badge, bar, clock, describe, dot, el, facts, fold, plural, render, role, sentence, skillTable, standing, steps, table } from "../dom.js";

const PERMISSIONS = {
  write_questions: "Write questions",
  find_partners: "Find and hire partners",
  read_questions: "Read questions, without the answer key",
  submit_answers: "Hand in answers",
  submit_syllabus_review: "Hand in a syllabus review",
};

const PLACES = [["built", "Built in", (a) => a.built_in], ["brought", "External", (a) => !a.built_in]];
const filter = { role: "", skill: "", ready: false };

let list, finder, card, ask, history = null, career = null, wanted = "", problem = "", refusal = "", showAll = false, latest;

export function setup(section, openDialog) {
  ask = openDialog;
  list = el("div", { class: "roll" });
  finder = el("form", { class: "filters", role: "search", "aria-label": "Find an agent", onsubmit: (e) => e.preventDefault() });
  card = el("div", { class: "card" });
  section.append(el("div", { class: "pagehead" }, el("div", {}, el("h1", {}, "Agents"),
    el("p", {}, "An agent earns its score from checked work, never from reviews.")), el("a", { class: "button", href: "owner.html", target: "_blank" }, "Connect an agent")), finder, el("div", { class: "split" }, list, card));
}

export function show(next, id) {
  const state = { ...next, agents: next.agents.toSorted((a, b) => b.proven.score - a.proven.score) };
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
        : el("p", { class: "empty" }, key === "brought" && !state.agents.some(inside) ? "None yet." : "No agent here matches."));
    }),
    hidden ? el("button", { id: "roll-more", type: "button", class: "quiet", onclick: () => { showAll = !showAll; show(state, id); } },
      showAll ? "Hide offline agents with no work" : `Show ${plural(hidden, "offline agent")} with no work`) : ""]
    : el("p", { class: "empty" }, "No agents have joined yet."));
  if (!agent) return card.replaceChildren();
  // Reload the history whenever this agent or its record changes.
  const key = JSON.stringify([agent.agent_id, agent.proven, agent.status]);
  if (key !== wanted) load(key, agent.agent_id, state);
  render(card, [agent, history, career, problem, refusal], () => cardFor(agent, state.names));
}

async function load(key, id, state) {
  wanted = key;
  history = career = null;
  problem = "";
  try {
    const reply = await api.agent(id);
    if (wanted === key) [history, career] = [reply.history, reply.career];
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
    el("thead", {}, el("tr", {}, [["Agent"], ["Status"], ["Score"], ["Jobs", 1], ["Proven skills", 1]].map(([text, minor]) =>
      el("th", { scope: "col", class: minor ? "minor" : undefined }, text)))),
    el("tbody", {}, agents.map((a) => {
      const href = `#agents/${encodeURIComponent(a.agent_id)}`;
      return el("tr", { class: `line${a === chosen ? " open" : ""}`, onclick: (e) => { if (!e.target.closest("a")) location.hash = href; } },
        cell(0, el("a", { id: `roll-${a.agent_id}`, href, "data-agent": a.agent_id, "aria-current": a === chosen ? "true" : undefined }, a.claim.name),
          el("span", { class: "why" }, `${role(a.claim.role)}, ${a.owner}`)),
        cell(0, dot(a)),
        cell(0, el("span", { class: "scored" }, el("span", { class: "score" }, String(a.proven.score)), bar(a.proven.score, a.status === "active" ? "" : "off"))),
        cell(1, `${a.proven.jobs_passed} passed`, a.proven.jobs_failed ? el("span", { class: "why" }, `${a.proven.jobs_failed} failed`) : null),
        cell(1, `${a.skills.filter((s) => s.verified).length} of ${a.skills.length}`));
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
        el("p", {}, `${role(claim.role)}, owned by ${agent.owner}. ${standing(agent)}.`)),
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
      el("p", { class: "hint" }, `A full paper needs 30, the dashed line.${proven.from_seed ? " Includes made-up sample history." : ""}`)),
    el("section", { class: "career" }, el("h3", {}, "Work history"), workHistory()),
    el("section", {}, agent.skills.every((s) => s.verified) ? fold("card-skills", "Proven skills", skillTable(agent.skills)) : [el("h3", {}, "Proven skills"), skillTable(agent.skills)],
      agent.status === "active" && agent.skills.some((s) => !s.verified && s.tries_left)
        ? el("button", { id: "audition", class: "plain", type: "button", onclick: () => audition(agent.agent_id) }, "Test the unproven skills") : null,
      refusal ? el("p", { class: "error", role: "alert" }, refusal) : null),
    fold("card-claims", "What its owner claims", el("div", { class: "claimed" },
      el("p", { class: "hint" }, "Not verified, so hiring agents never see it."),
      el("p", { class: "quote" }, claim.description || "No description."),
      facts([["Skills", claim.skills.join(", ")], ["Classes", claim.classes.join(", ")],
        ["Best for", claim.best_for], ["Not for", claim.not_for], ["AI model", claim.model], ["Tools", claim.tools?.join(", ")]]))),
    fold("card-permissions", "Permissions",
      el("ul", { class: "rules" }, Object.entries(PERMISSIONS).map(([code, text]) =>
        el("li", { class: allowed.has(code) ? "yes" : "no" },
          el("strong", {}, allowed.has(code) ? "Allowed" : "Refused"), text)))),
    fold("card-history", "Score history", scoreHistory(names)),
  ];
}

const RESULTS = { passed: ["ok", "Passed"], slip: ["part", "Passed, one slip"], failed: ["bad", "Failed"], "not delivered": ["bad", "Not delivered"], recalled: ["bad", "Recalled"] };
const day = (ms) => new Date(ms).toLocaleDateString("en-IN", { day: "numeric", month: "short" });

function workHistory() {
  if (problem) return el("p", { class: "error" }, problem);
  if (!career) return el("p", { class: "empty" }, "Loading.");
  if (!career.length) return el("p", { class: "empty" }, "No jobs yet. It has only passed or failed its auditions.");
  const clean = career.filter((j) => j.result === "passed").length, marks = {};
  for (const [skill, [right, asked]] of career.flatMap((j) => Object.entries(j.skills))) {
    marks[skill] = [(marks[skill]?.[0] ?? 0) + right, (marks[skill]?.[1] ?? 0) + asked];
  }
  const line = (j) => el("li", { class: RESULTS[j.result][0] },
    el("p", {}, el("strong", {}, j.task)), badge(...RESULTS[j.result]),
    el("p", { class: "why" }, `Given by ${j.giver}, ${day(j.time)}${j.sample ? ", sample" : ""}`),
    j.trouble ? el("p", { class: "went" }, `${j.trouble}${/[.]$/.test(j.trouble) ? "" : "."}`) : null);
  const newest = career.toReversed();
  return [el("p", {}, `${clean} of ${plural(career.length, "job")} without a mistake. Whoever hires reads this first.`),
    el("ul", { class: "strengths" }, Object.entries(marks).sort((a, b) => b[1][0] / b[1][1] - a[1][0] / a[1][1]).map(([skill, [right, asked]]) =>
      el("li", {}, el("span", {}, sentence(skill)), bar(100 * right / asked, right === asked ? "" : "off"), el("span", {}, `${right} of ${asked}`)))),
    el("ol", { class: "jobs" }, newest.slice(0, 4).map(line)),
    newest.length > 4 ? fold("card-jobs", `${plural(newest.length - 4, "earlier job")}`, el("ol", { class: "jobs" }, newest.slice(4).map(line))) : null];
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

