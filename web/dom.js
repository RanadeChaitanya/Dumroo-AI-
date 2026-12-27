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
  message_blocked: "had a message blocked",
  job_posted: "put a job on the board",
  applied: "applied for a job",
  passed_over: "chose not to apply for a job",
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
  audition_started: "was given an audition",
  audition_marked: "had its audition marked",
  key_replaced: "was given a new key by its owner",
  discussion_opened: "started a discussion about its answers",
  discussion_turn: "replied in a discussion",
  log_mismatch: "holds a receipt that this log contradicts",
  agent_stopped: "was stopped",
  agent_resumed: "was allowed to continue",
  agent_suspended: "was suspended",
};

// Marking red is kept for work that is wrong, blocked or recalled.
export const BAD = new Set(["join_refused", "message_blocked", "job_abandoned", "work_wrong",
  "planted_failed", "work_recalled", "paper_recalled", "paper_failed", "question_rejected",
  "agent_suspended", "log_mismatch"]);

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

export const OWNER = { owner_joined: "opened an account", owner_signed_in: "signed in",
  login_refused: "was refused a login", login_changed: "changed how they sign in" };

export function describe(event, names) {
  if (event.count) return REPEATED[event.action](event.count);
  const deed = event.action === "message_accepted"
    ? `sent a message: ${words(event.data.type ?? "").toLowerCase()}` : DEEDS[event.action];
  if (FATES[event.action]) return `${names[event.question_id] ?? "A question"} ${FATES[event.action]}`;
  if (!deed && names[event.question_id]) {
    return `${names[event.question_id]} was ${words(event.action.replace("question_", ""))}`;
  }
  if (event.action === "discussion_closed") return "A discussion ended";
  if (event.data.owner && OWNER[event.action]) return `${event.data.owner} ${OWNER[event.action]}`;
  if (!deed) return sentence(words(event.action));
  // The agent that was named in a forged message did nothing, so say so.
  const { claimed_sender: claimed, name } = event.data;
  if (claimed) return `Someone posing as ${names[claimed] ?? claimed} had a message blocked`;
  if (name && !event.agent_id) return `Someone calling itself ${name} was refused entry`;
  return `${names[event.agent_id] ?? (event.agent_id || "An unknown agent")} ${deed}`;
}

// A score out of 100. The number is always written next to it.
export const bar = (value, tone = "") => svg("svg", { class: `meter ${tone}`, viewBox: "0 0 100 6", preserveAspectRatio: "none", "aria-hidden": "true" },
  svg("rect", { class: "track", width: 100, height: 6 }), svg("rect", { class: "fill", width: value, height: 6 }));

// Scores over time as steps, because a score holds still between jobs.
export function steps(scores, height = 24) {
  const x = (i) => (100 * i) / scores.length, y = (score) => height - 2 - ((score - 10) / 90) * (height - 4);
  const path = scores.map((s, i) => `${i ? "V" : "M0 "}${y(s)}H${x(i + 1)}`).join("");
  return svg("svg", { class: "steps", viewBox: `0 0 100 ${height}`, preserveAspectRatio: "none", "aria-hidden": "true" },
    svg("line", { x1: 0, x2: 100, y1: y(30), y2: y(30) }), svg("path", { d: path }));
}

export const badge = (tone, text) => el("span", { class: `badge ${tone}` }, text);

export function dot(agent) {
  const tone = agent.status !== "active" ? "bad" : !agent.online ? "off" : agent.working ? "busy" : "ok";
  return el("span", { class: `dot ${tone}` }, standing(agent));
}

// A table whose rows open to show more. Rows are { id, cells, detail(), tone }.
export function ledger(label, headings, rows, open, toggle) {
  const cell = (tag, heading, props, ...content) => el(tag, { class: heading.minor ? "minor" : undefined, ...props }, ...content);
  return el("div", { class: "scroll panel", tabindex: "0", role: "region", "aria-label": label },
    el("table", { class: "ledger" },
      el("thead", {}, el("tr", {}, headings.map((h) => cell("th", h, { scope: "col" }, h.text)))),
      el("tbody", {}, rows.flatMap((row) => {
        const isOpen = open.has(row.id);
        const [first, ...rest] = row.cells;
        const line = el("tr", { class: `line ${row.tone ?? ""}${isOpen ? " open" : ""}`,
          onclick: (e) => e.target.closest("a, button, input") || getSelection().toString() || toggle(row.id) },
        el("td", {}, el("button", { id: `row-${row.id}`, class: "toggle", type: "button", "aria-expanded": String(isOpen),
          onclick: () => toggle(row.id) },
        svg("svg", { viewBox: "0 0 10 10", "aria-hidden": "true" }, svg("path", { d: "M3 1 L7 5 L3 9" })), el("span", {}, first))),
        rest.map((content, i) => cell("td", headings[i + 1], {}, content)));
        return isOpen ? [line, el("tr", { class: "detail" }, el("td", { colspan: headings.length }, row.detail()))] : [line];
      }))));
}

// What an agent claims next to what it has shown. "sure" is what so few tests can really support.
export const skillTable = (skills) => skills.length
  ? table(["Skill", "Standing", "Test questions right"], skills.map((s) => [sentence(s.skill),
    s.verified ? badge("ok", "Proven") : s.tries_left ? badge("off", "Only claimed") : badge("part", "No tries left"),
    s.asked ? el("span", {}, `${s.right} of ${s.asked}`, s.verified ? el("span", { class: "why" }, `Enough to trust it for ${s.sure}% of questions`) : null) : "None yet"]))
  : el("p", { class: "empty" }, "It claims nothing that the network can test.");

export const facts = (rows) => el("dl", { class: "facts" },
  rows.filter(([, value]) => value !== "" && value !== null && value !== undefined)
    .flatMap(([name, value]) => [el("dt", {}, name), el("dd", {}, value)]));

export function toggler(set, redraw) {
  return (id) => {
    if (!set.delete(id)) set.add(id);
    redraw();
  };
}

// Ten approvals, or forty blocked fake reviews, read better as one line.
const REPEATS = new Set(["question_approved", "question_rejected", "question_held", "question_reinstated", "question_replaced", "message_blocked", "joined"]);
export function together(events) {
  const lines = [];
  for (const event of events) {
    const last = lines.at(-1);
    const same = last?.action === event.action && last.paper_id === event.paper_id
      && (event.action !== "message_blocked" || last.reason === event.reason);
    if (REPEATS.has(event.action) && same) {
      lines[lines.length - 1] = { ...event, count: (last.count ?? 1) + 1,
        reason: last.reason === event.reason ? event.reason : "" };
    } else lines.push(event);
  }
  return lines;
}

export function entries(events, names, tell = describe) {
  return el("ol", { class: "entries" }, events.map((event) =>
    el("li", { class: BAD.has(event.action) ? "bad" : undefined },
      el("time", { datetime: new Date(event.time).toISOString() }, clock(event.time)),
      el("p", {}, el("a", { href: `#log/${event.seq}` }, tell(event, names))),
      event.reason ? el("p", { class: "why" }, event.reason) : null)));
}

export function table(headings, rows) {
  return el("div", { class: "scroll", tabindex: "0", role: "region", "aria-label": "Table" },
    el("table", {},
      el("thead", {}, el("tr", {}, headings.map((text) => el("th", { scope: "col" }, text)))),
      el("tbody", {}, rows.map((row) => el("tr", {}, row.map((cell) => el("td", {}, cell)))))));
}
