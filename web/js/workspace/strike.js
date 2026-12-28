import { api } from "../api.js";
import { clock, el, render } from "../dom.js";

// Attack the network from the workspace, and see the detector catch it on the same screen.
const CHOICES = [["impersonation", "Impersonate an agent"], ["fake-reviews", "Fake reviews"], ["bad-work", "Hand in fake work"],
  ["stolen-key", "Steal a key"], ["hidden-instructions", "Hide orders in a question"], ["surprise", "Surprise me"]];
let box, follow, latest, starting = "", problem = "", alerts = [], checked = -1, began = 0;

export function setup(section, started) {
  follow = started;
  box = el("section", { class: "strike", "aria-label": "Attack this network" });
  section.append(box);
}

async function launch(name) {
  if (starting || latest.attack?.state === "running") return;
  [starting, problem] = [name, ""];
  draw();
  try {
    await api.post(`/api/attacks/${name}`);
    await follow();
  } catch (error) {
    problem = error.message;
  }
  starting = "";
  draw();
}

export function show(state) {
  latest = state;
  const seq = state.events.at(-1)?.seq ?? 0;
  if (state.attack && state.attack.started !== began) [began, alerts, checked] = [state.attack.started, [], -1];
  if (began && seq !== checked) {
    checked = seq;
    const asked = began;
    api.alerts(began).then((next) => { if (asked === began) { alerts = next; draw(); } }).catch(() => { checked = -1; });
  }
  draw();
}

export const alertLine = (a) => el("li", {},
  el("div", {}, el("h3", {}, a.attack), el("p", {}, a.who, a.count > 1 ? `, ${a.count} times` : "")),
  el("div", {}, el("p", {}, a.what), el("p", { class: "why" }, `Caught by: ${a.method}`)),
  el("div", {}, el("strong", {}, `${a.action}.`), a.seconds === null ? null : el("p", { class: "why" }, `${a.seconds} seconds after the first sign`)),
  el("a", { href: `#log/${a.seq}` }, clock(a.last)));

function draw() {
  const { attack } = latest, busy = Boolean(starting) || attack?.state === "running";
  const running = attack?.state === "running" && !attack.surprise ? attack.name : starting;
  render(box, [busy, running, problem, attack, alerts], () => [
    el("div", { class: "launch" }, el("h2", {}, "Attack this network"),
      CHOICES.map(([name, text]) => el("button", { id: `strike-${name}`, type: "button", class: `plain${running === name ? " on" : ""}`, "aria-disabled": busy ? "true" : undefined, onclick: () => launch(name) }, text))),
    problem ? el("p", { class: "error", role: "alert" }, problem) : "",
    !attack ? "" : el("div", { class: "detected", "aria-live": "polite" },
      el("h3", {}, busy ? (alerts.length ? "Attack detected" : "Attack under way. Watching for it") : alerts.length ? "Attack detected" : "The detector found nothing in the last attack"),
      alerts.length ? el("ul", {}, alerts.slice(0, 4).map(alertLine)) : null,
      busy ? null : el("a", { href: `#attacks/${attack.name}` }, "Read the full report"))]);
}
