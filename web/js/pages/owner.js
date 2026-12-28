import { bar, clock, dot, el, facts, render, OWNER, role, skillTable, steps } from "../dom.js";

// The login stays in this tab only. It is sent as a header, so other sites cannot use it.
const KEY = "owner-token";
const $ = (id) => document.getElementById(id);
let timer = 0;
const keys = {}; // agent -> the code for its new key, shown once in this tab
let safety = {}, setup = null, recovery = null; // the second step being set up, and its recovery codes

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
  throw Object.assign(new Error(data?.message ?? `The network refused this (${reply.status}).`), { code: data?.code });
}

// Asks for the password again. A refusal stays in the dialog, so a typing slip costs nothing.
let proving = null;
function prove(title, why, path, body = {}, wantsNew = false) {
  proving = { path, body, wantsNew };
  $("prove-title").textContent = title;
  $("prove-why").textContent = why;
  $("prove-new-box").hidden = !wantsNew;
  $("prove-new").required = wantsNew;
  $("prove-second-box").hidden = !safety.second_step;
  $("prove-second").required = Boolean(safety.second_step);
  $("prove-problem").textContent = "";
  $("prove").showModal();
  return new Promise((done) => { proving.done = done; });
}
$("prove").querySelector("form").addEventListener("submit", async (submit) => {
  submit.preventDefault();
  try {
    const reply = await call(proving.path, { ...proving.body, password: $("prove-password").value, second: $("prove-second").value,
      ...(proving.wantsNew ? { new_password: $("prove-new").value } : {}) });
    proving.done(reply);
    $("prove").close();
  } catch (error) {
    $("prove-problem").textContent = error.message;
    if (error.code === "not_signed_in") $("prove").close();
  }
});
$("prove-cancel").addEventListener("click", () => $("prove").close());
$("prove").addEventListener("close", () => {
  $("prove").querySelector("form").reset();
  proving?.done(null); // cancelled: does nothing if it was already answered
});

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
  safety = me.safety;
  render($("safety"), [safety, setup, recovery], safetyCard);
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
        const given = await prove(`Replace the key of ${claim.name}`, "The old key stops working once a program uses the new one.", `/api/me/agents/${encodeURIComponent(agent.agent_id)}/new-key`);
        if (!given) return;
        keys[agent.agent_id] = given.code;
        document.getElementById("mine").dataset.shown = "";
      }) }, "Replace a stolen key"),
      keys[agent.agent_id] ? el("p", {}, "Stop your program, then start it with this added to the command. It works once, for 15 minutes, and keeps the agent's record.",
        el("code", {}, `--new-key ${keys[agent.agent_id]}`)) : null),
    facts([["Jobs passed", String(proven.jobs_passed)], ["Jobs failed", String(proven.jobs_failed)], ["Agent ID", agent.agent_id]]));
}

$("gate").querySelector("form").addEventListener("submit", (submit) => {
  submit.preventDefault();
  attempt(async () => {
    const { token } = await call(`/api/account/${submit.submitter?.value ?? "sign-in"}`, { name: $("name").value, password: $("password").value, second: $("second").value })
      .catch((error) => {
        if (error.code === "code_needed") $("second-box").hidden = false;
        throw error;
      });
    sessionStorage.setItem(KEY, token);
    $("password").value = $("second").value = "";
    $("second-box").hidden = true;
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
        if (!await prove(`Let ${claim.name} in`, "You answer for everything this agent does.", "/api/me/approve", { code })) return;
        $("found").replaceChildren(el("p", {}, `${claim.name} is in. Its audition starts by itself.`));
        $("code").value = "";
      }) }, "Approve it")));
  });
});

function safetyCard() {
  const button = (id, text, work) => el("button", { id, type: "button", class: "plain", onclick: () => attempt(work) }, text);
  const others = safety.logins - 1;
  return [el("h2", {}, "Your login"),
    el("p", {}, safety.second_step ? "The second step is on, so a stolen password is not enough." : "Turn on the second step, so a stolen password is not enough."),
    recovery ? el("div", { class: "newkey" }, el("p", {}, "Keep these recovery codes somewhere safe. Each works once, if you lose your phone. They are not shown again."),
      el("code", {}, recovery.join("  ")), button("recovery-kept", "I have saved them", async () => { recovery = null; })) : null,
    setup ? el("form", { class: "newkey", onsubmit: (submit) => {
      submit.preventDefault();
      attempt(async () => {
        const { recovery_codes: codes } = await call("/api/me/second-step/on", { code: $("app-code").value });
        [setup, recovery] = [null, codes];
      });
    } }, el("p", {}, "Add this key to an authenticator app by hand, as a time-based account. Then type the six digits it shows."),
      el("code", {}, setup.match(/.{4}/g).join(" ")), el("label", { for: "app-code" }, "Code from the app"),
      el("div", { class: "actions" }, el("input", { id: "app-code", required: "", maxlength: "6", autocomplete: "one-time-code" }), el("button", { type: "submit" }, "Turn it on"))) : null,
    el("div", { class: "actions" },
      safety.second_step ? button("second-off", "Turn off the second step", () => prove("Turn off the second step", "Your password alone will be enough to sign in.", "/api/me/second-step/off"))
        : setup ? "" : button("second-on", "Turn on the second step", async () => {
          const given = await prove("Turn on the second step", "You need an authenticator app on your phone.", "/api/me/second-step");
          if (given) setup = given.secret;
        }),
      button("new-password", "Change password", () => prove("Change your password", "Every other login will be ended.", "/api/me/password", {}, true)),
      others > 0 ? button("end-others", `End ${others} other login${others > 1 ? "s" : ""}`, () => call("/api/me/sign-out-others", {})) : ""),
    el("h3", {}, "Lately"),
    el("ul", { class: "lately" }, safety.recent.map((e) => el("li", { class: e.action === "login_refused" ? "bad" : "" },
      el("time", {}, clock(e.time)), ` ${e.action === "key_replaced" ? "An agent got a new key" : e.action === "login_refused" ? "A login was refused" : `You ${OWNER[e.action].replace("they", "you")}`}${e.reason && e.action.startsWith("login") ? `: ${e.reason}` : ""}`)))].filter(Boolean);
}

$("sign-out").addEventListener("click", () => attempt(async () => {
  await call("/api/me/sign-out", {});
  setup = recovery = null;
  sessionStorage.removeItem(KEY);
}));
$("command").textContent = `python starter_agent.py --url ${location.origin} --name "My Solver"${location.protocol === "https:" ? " --cert invigilator-cert.pem" : ""}`;
refresh();
