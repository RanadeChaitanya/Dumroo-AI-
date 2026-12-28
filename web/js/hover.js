import { bar, dot, el, plural, role, sentence, steps } from "./dom.js";
import { preview } from "./workspace/selection.js";

// A small card beside whatever names an agent or a decision. Shown on hover or keyboard focus.
const OPEN_MS = 150, CLOSE_MS = 200;
const box = el("div", { id: "hover", role: "tooltip", hidden: true });
let read, timer = 0, over = null;

export const agentLink = (id, names, text) => el("a", { class: "agent", href: `#agents/${encodeURIComponent(id)}`, "data-agent": id }, text ?? names[id] ?? id);

export function setup(getState) {
  read = getState;
  document.body.append(box);
  document.addEventListener("pointerover", (e) => e.pointerType !== "touch" && look(e.target));
  document.addEventListener("focusin", (e) => e.target.matches(":focus-visible") ? look(e.target) : close());
  document.addEventListener("focusout", () => look(null));
  document.addEventListener("keydown", (e) => e.key === "Escape" && close());
  addEventListener("hashchange", close);
  addEventListener("scroll", (e) => e.target.contains(over) && close(), true); // not when some other list scrolls
}

function look(node) {
  if (node && box.contains(node)) return clearTimeout(timer); // the card itself can be pointed at
  const next = node?.closest?.("[data-agent], [data-decision]") ?? null;
  if (next && next === over) return clearTimeout(timer);
  clearTimeout(timer);
  timer = next ? setTimeout(open, OPEN_MS, next) : setTimeout(close, CLOSE_MS);
}

function close() {
  clearTimeout(timer);
  over = null;
  box.hidden = true;
}

function open(node) {
  const state = read(), { agent, decision } = node.dataset;
  const content = decision ? preview(state.events.find((e) => e.seq === Number(decision)), state)
    : agentCard(state.agents.find((a) => a.agent_id === agent));
  if (!content || !node.isConnected) return close();
  over = node;
  box.replaceChildren(...content);
  box.hidden = false;
  const at = node.getBoundingClientRect(), { offsetWidth: w, offsetHeight: h } = box;
  box.style.left = `${Math.max(8, Math.min(at.left, innerWidth - w - 8))}px`;
  box.style.top = `${at.bottom + h + 14 < innerHeight ? at.bottom + 6 : Math.max(8, at.top - h - 6)}px`;
}

function agentCard(a) {
  if (!a) return null;
  const { claim, proven } = a, proved = a.skills.filter((s) => s.verified);
  const figure = (value, text) => el("div", {}, el("strong", {}, String(value)), el("span", {}, text));
  return [
    el("header", {}, el("div", {}, el("h3", {}, claim.name), el("p", {}, `${role(claim.role)}, ${a.owner}`)), dot(a)),
    el("div", { class: "rating" }, el("strong", {}, String(proven.score)), el("div", {}, bar(proven.score, a.status === "active" ? "" : "off"), steps(a.trend))),
    el("div", { class: "figures" }, figure(proven.jobs_passed, "jobs passed"), figure(proven.jobs_failed, "failed"),
      figure(proven.planted_total ? `${proven.planted_passed}/${proven.planted_total}` : "0", "planted passed")),
    el("p", { class: "tags" }, proved.length ? proved.map((s) => el("span", {}, sentence(s.skill))) : "No proven skills yet"),
    el("p", { class: "hint" }, `${a.built_in ? "Built in" : "External"}. ${plural(claim.tools?.length ?? 0, "tool")}. ${proven.from_seed ? "Includes sample history." : ""}`)];
}
