export const API_BASE = (
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000"
).replace(/\/+$/, "");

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
    throw new Error(message);
  }

  return response.json();
}

export function getHealth() {
  return request("/health");
}

export function getStats() {
  return request("/api/stats");
}

export function listChats(session_id = "default") {
  return request(`/api/agent/chats?session_id=${encodeURIComponent(session_id)}`);
}

export function createChat({ session_id = "default", title = "New chat" } = {}) {
  return request("/api/agent/chats", {
    method: "POST",
    body: JSON.stringify({ session_id, title }),
  });
}

export function getChat(chatId, session_id = "default") {
  return request(
    `/api/agent/chats/${encodeURIComponent(chatId)}?session_id=${encodeURIComponent(session_id)}`
  );
}

export function renameChat(chatId, title, session_id = "default") {
  return request(`/api/agent/chats/${encodeURIComponent(chatId)}`, {
    method: "PATCH",
    body: JSON.stringify({ session_id, title }),
  });
}

export function deleteChat(chatId, session_id = "default") {
  return request(
    `/api/agent/chats/${encodeURIComponent(chatId)}?session_id=${encodeURIComponent(session_id)}`,
    { method: "DELETE" }
  );
}

export function askMedGraph({
  query,
  mode = "hybrid",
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
  top_k_papers = 6,
  max_steps = 4,
  allow_live_pubmed = true,
  session_id = "default",
  chat_id = null,
}) {
  return request("/api/agent/ask", {
    method: "POST",
    body: JSON.stringify({
      query,
      mode,
      top_k_papers,
      max_steps,
      allow_live_pubmed,
      session_id,
      chat_id,
    }),
  });
}

export async function streamAgent({
  query,
  mode = "hybrid",
  top_k_papers = 6,
  max_steps = 4,
  allow_live_pubmed = true,
  session_id = "default",
  chat_id = null,
  onMeta,
  onStep,
  onDone,
}) {
  const response = await fetch(`${API_BASE}/api/agent/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      query,
      mode,
      top_k_papers,
      max_steps,
      allow_live_pubmed,
      session_id,
      chat_id,
    }),
  });

  if (!response.ok || !response.body) {
    let message = `Stream request failed (${response.status})`;
    try {
      const data = await response.json();
      if (data?.detail) message = data.detail;
    } catch {
      message = response.statusText || message;
    }
    throw new Error(message);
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

export function uploadHealthReport(file, session_id = "default") {
  const form = new FormData();
  form.append("file", file);
  form.append("session_id", session_id);
  return request("/api/agent/reports", {
    method: "POST",
    body: form,
  });
}

export function getMemory(session_id = "default", chat_id = null) {
  const params = new URLSearchParams({ session_id });
  if (chat_id) params.set("chat_id", chat_id);
  return request(`/api/agent/memory?${params.toString()}`);
}

export function addMemoryFact({ session_id = "default", category, fact }) {
  return request("/api/agent/memory/facts", {
    method: "POST",
    body: JSON.stringify({ session_id, category, fact }),
  });
}

export function deleteMemoryFact(factId, session_id = "default") {
  return request(
    `/api/agent/memory/facts/${factId}?session_id=${encodeURIComponent(session_id)}`,
    { method: "DELETE" }
  );
}

export function deleteHealthReport(reportId, session_id = "default") {
  return request(
    `/api/agent/reports/${reportId}?session_id=${encodeURIComponent(session_id)}`,
    { method: "DELETE" }
  );
}

export function clearMessages(session_id = "default", chat_id = null) {
  const params = new URLSearchParams({ session_id });
  if (chat_id) params.set("chat_id", chat_id);
  return request(`/api/agent/messages?${params.toString()}`, {
    method: "DELETE",
  });
}

export function clearMemory(session_id = "default") {
  return request(`/api/agent/memory?session_id=${encodeURIComponent(session_id)}`, {
    method: "DELETE",
  });
}

export function runCheckup(session_id = "default") {
  return request("/api/agent/checkup", {
    method: "POST",
    body: JSON.stringify({ session_id }),
  });
}

export function completeCheckup(session_id = "default", note = "Reviewed check-in") {
  return request("/api/agent/checkup/complete", {
    method: "POST",
    body: JSON.stringify({ session_id, checkup_type: "routine_review", note }),
  });
}