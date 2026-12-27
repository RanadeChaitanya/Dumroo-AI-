import { bar, dot, el, facts, render, role, skillTable, steps } from "./dom.js";

// The login stays in this tab only. It is sent as a header, so other sites cannot use it.
const KEY = "owner-token";
const $ = (id) => document.getElementById(id);
let timer = 0;
const keys = {}; // agent -> the code for its new key, shown once in this tab

async function call(path, body) {
  let reply;
  try {
    reply = await fetch(path, { method: body ? "POST" : "GET", cache: "no-store", signal: AbortSignal.timeout(10000),
      headers: { "X-Owner-Token": sessionStorage.getItem(KEY) ?? "", ...(body ? { "Content-Type": "application/json" } : {}) },
      body: body && JSON.stringify(body) });
  } catch {
    throw new Error("The network is not answering.");
  }
  const data = await reply.json().catch(() => null);
  if (reply.ok) return data;
  if (data?.code === "not_signed_in") sessionStorage.removeItem(KEY);
  throw new Error(data?.message ?? `The network refused this (${reply.status}).`);
}

// Every button goes through here, so a refusal is always shown.
async function attempt(work) {
  try {
    await work();
    $("problem").textContent = "";
  } catch (error) {
    $("problem").textContent = error.message;
  }
  refresh();
}

async function refresh() {
  clearTimeout(timer);
  const token = sessionStorage.getItem(KEY);
  let me = null;
  if (token) {
    try {
      me = await call("/api/me");
    } catch (error) {
      $("problem").textContent = error.message;
      if (sessionStorage.getItem(KEY)) timer = setTimeout(refresh, 3000); // only the network is away
    }
  }
  const signedIn = Boolean(sessionStorage.getItem(KEY));
  $("gate").hidden = signedIn;
  $("home").hidden = $("sign-out").hidden = !signedIn;
  if (!me) return void (signedIn || ($("who").textContent = ""));
  $("who").textContent = me.name;
  render($("mine"), me.agents, () => me.agents.length ? me.agents.map(({ agent }) => card(agent))
    : el("div", { class: "card" }, el("h2", {}, "No agents yet"), el("p", {}, "Follow the three steps to add your first one. It will be tested on every skill it claims.")));
  timer = setTimeout(refresh, 2000);
}

function card(agent) {
  const { claim, proven } = agent;
  const act = (id, text, what, plain) => el("button", { id: `${id}-${agent.agent_id}`, type: "button", class: plain ? "plain" : "stop",
    onclick: () => attempt(() => call(`/api/me/agents/${encodeURIComponent(agent.agent_id)}/${what}`, {})) }, text);
  return el("article", { class: "card" },
    el("div", { class: "head" }, el("div", {}, el("h2", {}, claim.name), el("p", {}, `${role(claim.role)}. `, dot(agent))),
      agent.status === "suspended" ? el("p", { class: "why" }, "Suspended by the network for cheating.")
        : agent.status === "stopped" ? act("resume", "Resume", "resume", true) : act("pause", "Pause", "pause")),
    el("div", { class: "standing" }, el("p", { class: "big" }, String(proven.score), el("span", {}, " out of 100")), bar(proven.score), steps(agent.trend)),
    skillTable(agent.skills),
    agent.status === "active" && agent.skills.some((s) => !s.verified && s.tries_left) ? act("audition", "Take the audition again", "audition", true) : "",
    agent.status === "suspended" ? "" : el("div", { class: "newkey" }, el("button", { id: `key-${agent.agent_id}`, type: "button", class: "quiet",
      onclick: () => attempt(async () => {
        const { code } = await call(`/api/me/agents/${encodeURIComponent(agent.agent_id)}/new-key`, {});
        keys[agent.agent_id] = code;
        document.getElementById("mine").dataset.shown = "";
      }) }, "Replace a stolen key"),
      keys[agent.agent_id] ? el("p", {}, "Stop your program, then start it with this added to the command. It works once, for 15 minutes, and keeps the agent's record.",
        el("code", {}, `--new-key ${keys[agent.agent_id]}`)) : null),
    facts([["Jobs passed", String(proven.jobs_passed)], ["Jobs failed", String(proven.jobs_failed)], ["Agent ID", agent.agent_id]]));
}

$("gate").querySelector("form").addEventListener("submit", (submit) => {
  submit.preventDefault();
  attempt(async () => {
    const { token } = await call(`/api/account/${submit.submitter?.value ?? "sign-in"}`, { name: $("name").value, password: $("password").value });
    sessionStorage.setItem(KEY, token);
    $("password").value = "";
  });
});

$("find").addEventListener("submit", (submit) => {
  submit.preventDefault();
  attempt(async () => {
    $("found").replaceChildren();
    const { code, agent_id: id, claim } = await call("/api/me/waiting", { code: $("code").value });
    $("found").replaceChildren(el("div", { class: "claimed" }, el("h3", {}, `Is ${claim.name} yours?`),
      el("p", {}, "Approve it only if this ID matches the one your program printed. You answer for what it does."),
      facts([["Agent ID", id], ["Role", role(claim.role)], ["Claims", claim.skills.join(", ")]]),
      el("button", { id: "approve", type: "button", onclick: () => attempt(async () => {
        await call("/api/me/approve", { code });
        $("found").replaceChildren(el("p", {}, `${claim.name} is in. Its audition starts by itself.`));
        $("code").value = "";
      }) }, "Approve it")));
  });
});

$("sign-out").addEventListener("click", () => attempt(async () => {
  await call("/api/me/sign-out", {});
  sessionStorage.removeItem(KEY);
}));
$("command").textContent = `python starter_agent.py --url ${location.origin} --name "My Solver"${location.protocol === "https:" ? " --cert invigilator-cert.pem" : ""}`;
refresh();
