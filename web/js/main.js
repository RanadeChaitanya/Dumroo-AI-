import { api, sample } from "./api.js";
import { el, render, sentence } from "./dom.js";
import * as hover from "./hover.js";
import * as paper from "./workspace/paper.js";
import * as report from "./pages/report.js";
import * as agents from "./pages/agents.js";
import * as attacks from "./pages/attacks.js";
import * as log from "./pages/log.js";
import * as evidence from "./pages/evidence.js";

const VIEWS = { paper, report, agents, attacks, log, evidence };
const TITLES = { paper: "Workspace", report: "Demo report", log: "Audit log", evidence: "Evaluation" };
const MODES = { live: "Live AI", record: "Recording", replay: "Test replies" };
const POLL_MS = 1000, BUSY_MS = 400; // faster while agents are working
const $ = (id) => document.getElementById(id);

let state = null, events = [], lastSeq = 0, paperId = "", trouble = null, timer = 0, turn = 0, shown = false;

function route() {
  const [name, id = ""] = location.hash.slice(1).split("/");
  return { name: name in VIEWS ? name : "paper", id: decodeURIComponent(id) };
}

function draw() {
  const { name, id } = route();
  document.title = `${TITLES[name] ?? sentence(name)}, Invigilator`;
  const entered = $(`view-${name}`).hidden || !shown;
  for (const view of Object.keys(VIEWS)) $(`view-${view}`).hidden = view !== name;
  for (const link of document.querySelectorAll("nav a")) {
    if (link.hash === `#${name}`) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  $("stop-all").hidden = !state || state.paused;
  render($("notices"), [!state, state?.paused, state?.no_key, trouble?.code, trouble?.message], notices);
  if (!state) return;
  $("mode").textContent = MODES[state.mode] ?? state.mode;
  shown = true;
  VIEWS[name].show(state, id, entered);
}

function notices() {
  const list = [];
  if (!state && !trouble) list.push(el("p", { class: "notice" }, "Loading the network."));
  if (sample) list.push(el("p", { class: "notice" }, "You are looking at made-up sample data."));
  if (trouble?.code === "token") {
    list.push(el("p", { class: "notice bad" }, "This page needs the operator link. Copy the full address that the server printed when it started, including the part after #."));
  } else if (trouble && !state) {
    list.push(el("p", { class: "notice bad" }, `${trouble.message} Check that it is running. Trying again every second.`));
  } else if (trouble) {
    list.push(el("p", { class: "notice bad" }, `${trouble.message} What you see may be out of date. Trying again every second.`));
  }
  if (state?.no_key) list.push(el("p", { class: "notice bad" }, "The agents need a Gemini key to think. Add GEMINI_API_KEY to the .env file and start the server again."));
  if (state?.paused) {
    list.push(el("div", { class: "notice paused" },
      el("p", {}, "All agents are stopped. No messages, no work."),
      el("button", { id: "resume-all", type: "button", onclick: () => ask({
        title: "Resume the network?", help: "Agents can send messages and take work again. Anyone you stopped one by one stays stopped.",
        go: "Resume network", path: "/api/resume" }) }, "Resume network")));
  }
  return list;
}

async function poll() {
  clearTimeout(timer);
  const mine = ++turn;
  try {
    const next = await api.state(lastSeq, paperId);
    if (mine !== turn) return; // a newer request has taken over
    events = events.concat(next.events.filter((e) => e.seq > lastSeq)).slice(-2000);
    lastSeq = events.at(-1)?.seq ?? 0;
    const names = Object.fromEntries(next.agents.map((a) => [a.agent_id, a.claim.name]));
    for (const q of next.paper?.questions ?? []) names[q.question_id] = `Question ${q.position}`;
    state = { ...next, events, names: { ...names, human: "You", server: "The network" } };
    trouble = null;
  } catch (error) {
    if (mine !== turn) return;
    trouble = error;
  }
  draw();
  // A wrong token stays wrong, so wait for a new link instead of asking again.
  if (!document.hidden && !sample && trouble?.code !== "token") timer = setTimeout(poll, state?.agents.some((a) => a.working) ? BUSY_MS : POLL_MS);
}

let action = null;

export function ask(next) {
  action = next;
  $("ask-title").textContent = next.title;
  $("ask-help").textContent = next.help;
  $("ask-go").textContent = next.go;
  $("ask-go").className = next.path.endsWith("stop") ? "stop" : "";
  $("ask-error").textContent = $("ask-reason").value = "";
  $("ask").showModal();
  $("ask-reason").focus();
}

$("ask").querySelector("form").addEventListener("submit", async (submit) => {
  submit.preventDefault();
  try {
    await api.post(action.path, { reason: $("ask-reason").value.trim() });
    $("ask").close();
    poll();
  } catch (error) {
    $("ask-error").textContent = error.message;
  }
});
$("ask-cancel").addEventListener("click", () => $("ask").close());
$("stop-all").addEventListener("click", () => ask({
  title: "Stop the network?", help: "No messages will be delivered and no work can start until you resume.",
  go: "Stop network", path: "/api/stop" }));

const follow = () => {
  paperId = ""; // so the workspace shows the paper under attack
  return poll();
};
paper.setup($("view-paper"), (id) => {
  paperId = id;
  if (sample) [events, lastSeq] = [[], 0]; // each sample paper has a log of its own
  poll();
}, follow);
agents.setup($("view-agents"), ask);
attacks.setup($("view-attacks"), follow);
report.setup($("view-report"), follow);
log.setup($("view-log"));
evidence.setup($("view-evidence"));
hover.setup(() => state);

addEventListener("hashchange", () => {
  if (location.hash.startsWith("#token=")) return location.reload();
  if (location.hash === "#main") return $("main").focus();
  draw();
  const picked = route().name === "agents" && route().id && matchMedia("(max-width: 48rem)").matches;
  if (picked) document.querySelector(".card").scrollIntoView();
  else scrollTo(0, 0);
});
document.addEventListener("visibilitychange", () => document.hidden ? clearTimeout(timer) : poll());
draw();
poll();
