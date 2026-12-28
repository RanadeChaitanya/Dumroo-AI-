import { listed, plural, role, words } from "./dom.js";

// Turns each entry of the event log into one flat log record. The runtime log and audit log share it.
export const NETWORK = "server";

// action: [component, operation, status]. A status is "ok" unless named here.
const CODES = {
  joined: ["registry", "agent.register"], join_refused: ["registry", "agent.register", "refused"],
  message_accepted: ["gateway", "message.verify"], message_blocked: ["gateway", "message.verify", "blocked"],
  paper_requested: ["scheduler", "paper.request"], job_posted: ["matcher", "partner.search"],
  applied: ["matcher", "partner.apply"], passed_over: ["matcher", "partner.apply", "declined"],
  shortlisted: ["matcher", "partner.shortlist"], hired: ["matcher", "partner.select"],
  job_accepted: ["scheduler", "job.accept"], job_declined: ["scheduler", "job.accept", "declined"],
  job_abandoned: ["scheduler", "job.deliver", "failed"], result_received: ["scheduler", "job.deliver"],
  query_sent: ["peer", "query.send"], query_answered: ["peer", "query.answer"],
  discussion_opened: ["peer", "dispute.open", "disputed"], discussion_turn: ["peer", "dispute.argue"], discussion_closed: ["peer", "dispute.close"],
  question_approved: ["verifier", "question.verify"], question_rejected: ["verifier", "question.verify", "rejected"],
  planted_passed: ["verifier", "planted.check"], planted_failed: ["verifier", "planted.check", "failed"],
  job_passed: ["verifier", "job.verify"], work_wrong: ["verifier", "job.verify", "failed"],
  audition_started: ["verifier", "audition.start"], audition_marked: ["verifier", "audition.mark"],
  spot_check: ["verifier", "paper.recheck"], paper_released: ["release", "paper.release"], paper_failed: ["release", "paper.release", "failed"],
  paper_recalled: ["recall", "paper.recall", "recalled"], question_held: ["recall", "question.hold", "held"],
  question_reinstated: ["recall", "question.reinstate"], question_replaced: ["recall", "question.withdraw", "withdrawn"], work_recalled: ["recall", "work.revoke", "recalled"],
  accounts_linked: ["identity", "account.link"], review_received: ["reputation", "review.ignore"], agent_suspended: ["reputation", "agent.suspend", "suspended"],
  agent_stopped: ["operator", "agent.stop", "stopped"], agent_resumed: ["operator", "agent.resume"],
  network_stopped: ["operator", "network.stop", "stopped"], network_resumed: ["operator", "network.resume"],
  owner_joined: ["accounts", "owner.register"], owner_signed_in: ["accounts", "owner.login"], login_refused: ["accounts", "owner.login", "refused"],
  key_rolled: ["identity", "key.roll"], login_changed: ["accounts", "login.change"], key_replaced: ["accounts", "key.replace"], log_mismatch: ["audit", "receipt.compare", "failed"],
};
const ERRORS = new Set(["blocked", "failed", "refused", "suspended", "recalled"]);
const WARNINGS = new Set(["flagged", "rejected", "declined", "disputed", "held", "withdrawn", "stopped", "not confirmed"]);
export const COMPONENTS = ["agent.model", "agent.tool", ...new Set(Object.values(CODES).map(([component]) => component))];
export const LEVELS = ["DEBUG", "INFO", "WARN", "ERROR"];
const MODEL_STEPS = { setter: "Draft questions", rewrite: "Rewrite questions", choose_partner: "Compare candidates", solver: "Solve questions",
  syllabus: "Review questions", discuss_solver: "Re-examine an answer", discuss_setter: "Re-examine an answer" };

export const stepOf = (call) => MODEL_STEPS[call.prompt_version.replace(/(\+brief)?-[^-]*$/, "")];
export const partOf = (data) => data.part?.length ? ` for ${listed(data.part)}` : "";
const scored = (c) => `${c.name} ${c.proven?.score ?? c.score}`;

function selected(event) {
  const { candidates = [] } = event.data, pick = candidates.find((c) => c.agent_id === event.agent_id);
  const rest = candidates.filter((c) => c !== pick);
  return `${pick ? `Selected ${scored(pick)}${rest.length ? ` over ${listed(rest.map(scored))}` : ", no other candidate"}. ` : ""}${event.reason}`;
}

export const checkText = (reason) => reason.replace(/^Disagrees with the key on 0 of (\d+) questions?/, "Agrees with the key on all $1 questions");

const MESSAGE = {
  spot_check: (d, e) => checkText(e.reason),
  message_accepted: (d) => `${d.type}: signature, timestamp and nonce valid`,
  message_blocked: (d, e) => `${d.type ? `${d.type}: ` : ""}${e.reason}`,
  paper_requested: (d) => `Class ${d.school_class}, ${plural(d.count, "question")}: ${listed(d.skills ?? [d.topic])}`,
  job_posted: (d, e) => `${role(d.role)} required for ${listed(d.skills)}, ${plural(d.questions, "question")}. ${e.reason}`,
  shortlisted: (d) => `${role(d.role)} shortlist: ${listed(d.candidates.map(scored))}`,
  hired: (d, e) => selected(e),
  job_accepted: () => "Offer accepted, work started",
  result_received: (d) => `${plural(d.items, "item")} delivered`,
  planted_passed: () => "Known-answer question correct",
  planted_failed: () => "Known-answer question incorrect",
  query_answered: (d, e) => `${e.reason}${d.values ? `: ${Object.entries(d.values).map(([q, v]) => `${q}=${v}`).join(", ")}` : ""}`,
};

// `calls` are the AI calls the agents reported. `live` is false once nothing can still be running.
export function records(events, { calls = [], live = false } = {}) {
  const byJob = {}, waiting = {}, searches = [], asked = {}, model = {}, out = [];
  for (const call of calls) (byJob[`${call.job_id} ${stepOf(call)}`] ??= []).push(call);
  let began = 0;
  const close = (record, time) => { if (record) Object.assign(record, { status: record.call?.error ? "failed" : "ok", duration: time - record.time, running: false }); };
  for (const event of events) {
    const { action, data, time, agent_id: me, job_id: job } = event;
    const [component, operation, status = "ok"] = CODES[action] ?? ["network", action.replaceAll("_", ".")];
    const row = { id: `e${event.seq}`, event, seq: event.seq, time, component, operation, status, agent: me || NETWORK, target: "", job,
      question: event.question_id, duration: null, tokens: null, model: "", running: false, message: (MESSAGE[action]?.(data, event) ?? event.reason) || `${data.owner ?? data.name ?? ""} ${words(action)}`.trim() };
    // An agent does one thing at a time, so its next sign of life ends its model call
    if (action === "message_accepted" || action === "agent_step") { close(model[me], time); delete model[me]; }
    if (action === "message_accepted") row.target = data.recipient;
    if (action === "paper_requested") began = time;
    if (action === "paper_released" && began) row.duration = time - began;
    if (action === "job_posted") searches.push(Object.assign(row, { running: true, status: "open" }));
    if (action === "hired") {
      Object.assign(row, { agent: data.by === "human" || !data.by ? NETWORK : data.by, target: me, running: true, status: "offered" });
      const search = searches.find((s) => s.running && s.event.data.role === data.role && (!data.part?.length || data.part.join() === s.event.data.skills.join()));
      if (search) { close(search, time); row.duration = search.duration; }
      waiting[job] = row;
    }
    if (action === "job_accepted" || action === "job_declined") {
      if (waiting[job]) { row.duration = time - waiting[job].time; Object.assign(waiting[job], { running: false, status: action === "job_accepted" ? "ok" : "declined" }); }
    }
    if (action === "result_received") row.duration = data.took_ms;
    if (action === "query_sent") asked[job] = Object.assign(row, { target: data.to, running: true, status: "waiting" });
    if (action === "query_answered") { row.target = data.to; if (asked[job]) { row.duration = time - asked[job].time; close(asked[job], time); } }
    if (action === "spot_check" && /^Disagrees with the key on [1-9]/.test(event.reason)) row.status = "disputed";
    if (action === "spot_check" && event.reason.startsWith("Not finished")) row.status = "not confirmed";
    if (action === "agent_step") {
      Object.assign(row, { component: `agent.${data.kind}`, operation: data.kind === "model" ? "model.generate" : `tool.${words(data.name).toLowerCase().replaceAll(" ", "_")}` });
      if (data.kind === "model") {
        const call = byJob[`${job} ${data.name}`]?.shift();
        Object.assign(row, { model: event.reason, call, tokens: call?.tokens_in ? call.tokens_in + call.tokens_out : null, message: `${data.name} with ${event.reason}${call?.error ? `. ${call.error}` : ""}`, running: true, status: "running" });
        model[me] = row;
      } else {
        row.message = `${data.checked ? `${data.checked - data.flagged} of ${data.checked} clear. ` : ""}${event.reason}${data.items?.length ? `: ${data.items.join("; ")}` : ""}`;
        if (data.flagged) row.status = "flagged";
      }
    }
    out.push(row);
  }
  for (const row of out) {
    if (row.running && !live) Object.assign(row, { running: false, status: "unfinished" });
    row.level = ERRORS.has(row.status) ? "ERROR" : WARNINGS.has(row.status) ? "WARN" : row.event.action === "message_accepted" ? "DEBUG" : "INFO";
  }
  return out;
}

export const stamp = (ms) => `${new Date(ms).toLocaleTimeString("en-GB", { hour12: false })}.${String(ms % 1000).padStart(3, "0")}`;
export const span = (ms) => ms < 1000 ? `${Math.max(0, Math.round(ms))} ms` : ms < 60000 ? `${(ms / 1000).toFixed(2)} s` : `${Math.floor(ms / 60000)} m ${Math.floor(ms / 1000) % 60} s`;
// Job IDs start with the paper's, which the page already names
export const shortJob = (job, paper) => paper && job.startsWith(`${paper}-`) ? job.slice(paper.length + 1) : job;
