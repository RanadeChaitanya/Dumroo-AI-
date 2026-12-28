// Talks to the server.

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
  state: (after, paper) => call(`/api/state?after=${after}&paper=${id(paper)}`),
  agent: (agent) => call(`/api/agents/${id(agent)}`),
  trace: (question) => call(`/api/questions/${id(question)}/trace`),
  attacks: () => call("/api/attacks"),
  alerts: (since = 0) => call(`/api/alerts?since=${since}`),
  evals: () => call("/api/evals"),
  log: (after, afterCall) => call(`/api/log?after=${after}&after_call=${afterCall}`),
  logCheck: () => call("/api/log-check"),
  post: (path, body = {}, wait) => call(path, body, wait),
};
