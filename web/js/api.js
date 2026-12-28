// Talks to the server, or to the files in sample/ when the address has ?sample=1.
export const sample = new URLSearchParams(location.search).has("sample");

// The token arrives after #, which browsers never send to a server, and leaves the address bar.
const given = new URLSearchParams(location.hash.slice(1)).get("token");
if (given) {
  sessionStorage.setItem("token", given);
  history.replaceState(null, "", location.pathname + location.search + "#paper");
}

export class ApiError extends Error {
  constructor(code, message) {
    super(message);
    this.code = code;
  }
}

async function request(path, options = {}) {
  let reply;
  try {
    reply = await fetch(path, { ...options, cache: "no-store", signal: AbortSignal.timeout(options.wait ?? 10000) });
  } catch {
    throw new ApiError("offline", "The server is not answering.");
  }
  const body = await reply.json().catch(() => null);
  if (!reply.ok) {
    const code = [401, 403].includes(reply.status) ? "token" : body?.code ?? "failed";
    throw new ApiError(code, body?.message ?? `The server refused this (${reply.status}).`);
  }
  return body;
}

function call(path, body, wait) {
  const headers = { "X-Operator-Token": sessionStorage.getItem("token") ?? "" };
  if (body === undefined) return request(path, { headers });
  headers["Content-Type"] = "application/json";
  return request(path, { method: "POST", headers, body: JSON.stringify(body), wait });
}

const id = encodeURIComponent;

export const api = {
  state(after, paper) {
    if (sample) return request(`sample/state-${id(paper || "paper_14")}.json`);
    return call(`/api/state?after=${after}&paper=${id(paper)}`);
  },
  agent: (agent) => sample ? request(`sample/agent-${id(agent)}.json`) : call(`/api/agents/${id(agent)}`),
  trace: (question) => sample ? request("sample/trace.json") : call(`/api/questions/${id(question)}/trace`),
  attacks: () => sample ? request("sample/attacks.json") : call("/api/attacks"),
  alerts: async (since = 0) => sample ? [] : call(`/api/alerts?since=${since}`),
  evals: () => sample ? request("sample/evals.json") : call("/api/evals"),
  log: (after, afterCall) => sample ? request("sample/log.json") : call(`/api/log?after=${after}&after_call=${afterCall}`),
  logCheck: async () => sample ? { events: 0, first_bad: 0, newest: "", holders: {} } : call("/api/log-check"),
  async post(path, body = {}, wait) {
    if (sample) throw new ApiError("sample", "This is sample data, so nothing was changed.");
    return call(path, body, wait);
  },
};
