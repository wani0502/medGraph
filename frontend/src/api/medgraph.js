export const API_BASE = (
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000"
).replace(/\/+$/, "");

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
  });

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const data = await response.json();
      if (data?.detail) {
        message = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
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

export function askMedGraph({
  query,
  mode = "hybrid",
  top_k_papers = 6,
  top_k_entities = 6,
  edge_limit = 25,
  path_limit = 8,
  generate_answer = true,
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
    }),
  });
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

export function askAgent({
  query,
  mode = "hybrid",
  top_k_papers = 6,
  max_steps = 4,
  allow_live_pubmed = true,
}) {
  return request("/api/agent/ask", {
    method: "POST",
    body: JSON.stringify({
      query,
      mode,
      top_k_papers,
      max_steps,
      allow_live_pubmed,
    }),
  });
}
