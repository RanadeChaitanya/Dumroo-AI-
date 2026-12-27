// Page building. Text only ever becomes a text node, so an agent's words can never run as code.

export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat().filter((child) => child !== null && child !== undefined));
  return node;
}

// SVG needs its own namespace. Attributes only, because the server forbids inline styles.
export function svg(tag, attributes, ...children) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  node.append(...children);
  return node;
}

// Swap contents only when the data changed, and keep keyboard focus where it was.
export function render(box, data, build) {
  const now = JSON.stringify(data);
  if (box.dataset.shown === now) return;
  box.dataset.shown = now;
  const focused = box.contains(document.activeElement) ? document.activeElement.id : "";
  box.replaceChildren(...[build()].flat());
  if (focused) document.getElementById(focused)?.focus({ preventScroll: true });
}

export const clock = (ms) => new Date(ms).toLocaleTimeString("en-IN", { hour12: false });

export const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

export function listed(items) {
  return items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items.at(-1)}`;
}

export const words = (code) => code.replaceAll("_", " ").replaceAll("-", " ");

export const sentence = (text) => text.charAt(0).toUpperCase() + text.slice(1);

const ROLES = { setter: "Setter", solver: "Solver", syllabus: "Syllabus checker" };
export const role = (code) => ROLES[code] ?? code;

export function standing(agent) {
  if (agent.status !== "active") return sentence(agent.status);
  if (!agent.online) return "Offline";
  return agent.working ? "Working" : "Ready";
}

const DEEDS = {
  joined: "joined the network",
  join_refused: "was refused entry",
  message_accepted: "sent a message",
  message_blocked: "had a message blocked",
  shortlisted: "was given a shortlist",
  hired: "was hired",
  job_accepted: "accepted a job",
  job_declined: "declined a job",
  result_received: "handed in work",
  job_passed: "passed the checks",
  job_abandoned: "did not deliver",
  work_wrong: "handed in wrong work",
  planted_failed: "failed a planted question",
  planted_passed: "passed a planted question",
  work_recalled: "had past work recalled",
  review_received: "got a review, which earns no points",
  spot_check: "checked a finished paper",
  agent_stopped: "was stopped",
  agent_resumed: "was allowed to continue",
  agent_suspended: "was suspended",
};

// Marking red is kept for work that is wrong, blocked or recalled.
export const BAD = new Set(["join_refused", "message_blocked", "job_abandoned", "work_wrong",
  "planted_failed", "work_recalled", "paper_recalled", "paper_failed", "question_rejected",
  "agent_suspended"]);

const FATES = {
  question_held: "was put on hold",
  question_reinstated: "was checked again and kept",
  question_replaced: "was withdrawn",
};

const REPEATED = {
  question_approved: (n) => `${n} questions were approved`,
  message_blocked: (n) => `${n} messages were blocked`,
  joined: (n) => `${n} agents joined the network`,
  question_held: (n) => `${n} questions were put on hold`,
  question_reinstated: (n) => `${n} questions were checked again and kept`,
  question_rejected: (n) => `${n} questions were rejected`,
  question_replaced: (n) => `${n} questions were withdrawn`,
};

export function describe(event, names) {
  if (event.count) return REPEATED[event.action](event.count);
  const deed = DEEDS[event.action];
  if (FATES[event.action]) return `${names[event.question_id] ?? "A question"} ${FATES[event.action]}`;
  if (!deed && names[event.question_id]) {
    return `${names[event.question_id]} was ${words(event.action.replace("question_", ""))}`;
  }
  if (!deed) return sentence(words(event.action));
  // The agent that was named in a forged message did nothing, so say so.
  const { claimed_sender: claimed, name } = event.data;
  if (claimed) return `Someone posing as ${names[claimed] ?? claimed} had a message blocked`;
  if (name && !event.agent_id) return `Someone calling itself ${name} was refused entry`;
  return `${names[event.agent_id] ?? (event.agent_id || "An unknown agent")} ${deed}`;
}

export function entries(events, names, tell = describe) {
  return el("ol", { class: "entries" }, events.map((event) =>
    el("li", { class: BAD.has(event.action) ? "bad" : undefined },
      el("time", { datetime: new Date(event.time).toISOString() }, clock(event.time)),
      el("p", {}, tell(event, names)),
      event.reason ? el("p", { class: "why" }, event.reason) : null)));
}

export function table(headings, rows) {
  return el("div", { class: "scroll", tabindex: "0", role: "region", "aria-label": "Table" },
    el("table", {},
      el("thead", {}, el("tr", {}, headings.map((text) => el("th", { scope: "col" }, text)))),
      el("tbody", {}, rows.map((row) => el("tr", {}, row.map((cell) => el("td", {}, cell)))))));
}
