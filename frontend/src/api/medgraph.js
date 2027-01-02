export const API_BASE = (
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000"
).replace(/\/+$/, "");

let unauthorizedHandler = null;

export function setUnauthorizedHandler(handler) {
  unauthorizedHandler = typeof handler === "function" ? handler : null;
}

function buildError(message, status) {
  const error = new Error(message);
  error.status = status;
  return error;
}

async function request(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (
    options.body &&
    !(options.body instanceof FormData) &&
    !headers["Content-Type"]
  ) {
    headers["Content-Type"] = "application/json";
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    credentials: "include",
    headers,
  });

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const data = await response.json();
      if (data?.detail) {
        message =
          typeof data.detail === "string"
            ? data.detail
            : JSON.stringify(data.detail);
      }
    } catch {
      message = response.statusText || message;
    }
    if (response.status === 401) {
      unauthorizedHandler?.();
    }
    throw buildError(message, response.status);
  }

  return response.json();
}

export function getHealth() {
  return request("/health");
}

export function getStats() {
  return request("/api/stats");
}

export function listChats() {
  return request("/api/agent/chats");
}

export function createChat({ title = "New chat" } = {}) {
  return request("/api/agent/chats", {
    method: "POST",
    body: JSON.stringify({ title }),
  });
}

export function getChat(chatId) {
  return request(`/api/agent/chats/${encodeURIComponent(chatId)}`);
}

export function renameChat(chatId, title) {
  return request(`/api/agent/chats/${encodeURIComponent(chatId)}`, {
    method: "PATCH",
    body: JSON.stringify({ title }),
  });
}

export function deleteChat(chatId) {
  return request(`/api/agent/chats/${encodeURIComponent(chatId)}`, {
    method: "DELETE",
  });
}

export function askMedGraph({
  query,
  mode = "hybrid",
  task_mode = "research",
  top_k_papers = 6,
  top_k_entities = 6,
  edge_limit = 25,
  path_limit = 8,
  generate_answer = true,
  session_id = "default",
  chat_id = null,
}) {
  return request("/api/ask", {
    method: "POST",
    body: JSON.stringify({
      query,
      mode,
      task_mode,
      top_k_papers,
      top_k_entities,
      edge_limit,
      path_limit,
      generate_answer,
      session_id,
      chat_id,
    }),
  });
}

export function askAgent({
  query,
  mode = "hybrid",
  task_mode = "research",
  top_k_papers = 6,
  max_steps = 4,
  allow_live_pubmed = true,
  chat_id = null,
}) {
  return request("/api/agent/ask", {
    method: "POST",
    body: JSON.stringify({
      query,
      mode,
      task_mode,
      top_k_papers,
      max_steps,
      allow_live_pubmed,
      chat_id,
    }),
  });
}

export async function streamAgent({
  query,
  mode = "hybrid",
  task_mode = "research",
  top_k_papers = 6,
  max_steps = 4,
  allow_live_pubmed = true,
  chat_id = null,
  onMeta,
  onStep,
  onDone,
}) {
  const response = await fetch(`${API_BASE}/api/agent/stream`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      query,
      mode,
      task_mode,
      top_k_papers,
      max_steps,
      allow_live_pubmed,
      chat_id,
    }),
  });

  if (!response.ok || !response.body) {
    let message = `Stream request failed (${response.status})`;
    try {
      const data = await response.json();
      if (data?.detail) {
        message =
          typeof data.detail === "string"
            ? data.detail
            : JSON.stringify(data.detail);
      }
    } catch {
      message = response.statusText || message;
    }
    if (response.status === 401) {
      unauthorizedHandler?.();
    }
    throw buildError(message, response.status);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let receivedDone = false;

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");

    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const rawEvent = buffer.slice(0, boundary).trim();
      buffer = buffer.slice(boundary + 2);
      boundary = buffer.indexOf("\n\n");
      if (!rawEvent) continue;

      let eventName = "message";
      const dataLines = [];
      for (const line of rawEvent.split("\n")) {
        if (line.startsWith("event:")) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trim());
        }
      }
      if (dataLines.length === 0) continue;

      const payload = JSON.parse(dataLines.join("\n"));
      if (eventName === "meta") {
        onMeta?.(payload);
      } else if (eventName === "step") {
        onStep?.(payload);
      } else if (eventName === "done") {
        receivedDone = true;
        onDone?.(payload);
      } else if (eventName === "error") {
        throw new Error(payload?.detail || "Agent stream failed.");
      }
    }
  }

  if (!receivedDone) {
    throw new Error("Stream ended before returning a final answer.");
  }
}

export function searchGraph(q, mode = "hybrid", top_k_papers = 8) {
  const params = new URLSearchParams({
    q,
    mode,
    top_k_papers: String(top_k_papers),
  });
  return request(`/api/search?${params.toString()}`);
}

export function getEntity(entityId, limit = 40) {
  return request(`/api/entity/${encodeURIComponent(entityId)}?limit=${limit}`);
}

export function getPaper(pmid) {
  return request(`/api/paper/${encodeURIComponent(pmid)}`);
}

export function getGraphSlice({ entity_type, relation, limit = 80 } = {}) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (entity_type) params.set("entity_type", entity_type);
  if (relation) params.set("relation", relation);
  return request(`/api/graph?${params.toString()}`);
}

export function uploadHealthReport(file) {
  const form = new FormData();
  form.append("file", file);
  return request("/api/agent/reports", {
    method: "POST",
    body: form,
  });
}

export function getMemory(session_id = "default", chat_id = null) {
  const params = new URLSearchParams();
  if (chat_id) params.set("chat_id", chat_id);
  const queryString = params.toString();
  return request(
    queryString ? `/api/agent/memory?${queryString}` : "/api/agent/memory"
  );
}

export function addMemoryFact({ category, fact }) {
  return request("/api/agent/memory/facts", {
    method: "POST",
    body: JSON.stringify({ category, fact }),
  });
}

export function deleteMemoryFact(factId) {
  return request(`/api/agent/memory/facts/${encodeURIComponent(factId)}`, {
    method: "DELETE",
  });
}

export function deleteHealthReport(reportId) {
  return request(`/api/agent/reports/${encodeURIComponent(reportId)}`, {
    method: "DELETE",
  });
}

export function clearMessages(session_id = "default", chat_id = null) {
  const params = new URLSearchParams();
  if (chat_id) params.set("chat_id", chat_id);
  const queryString = params.toString();
  return request(
    queryString ? `/api/agent/messages?${queryString}` : "/api/agent/messages",
    { method: "DELETE" }
  );
}

export function clearMemory() {
  return request("/api/agent/memory", {
    method: "DELETE",
  });
}

export function runCheckup() {
  return request("/api/agent/checkup", {
    method: "POST",
  });
}

export function completeCheckup(
  session_id = "default",
  note = "Reviewed check-in"
) {
  return request("/api/agent/checkup/complete", {
    method: "POST",
    body: JSON.stringify({ checkup_type: "routine_review", note }),
  });
}