
export const API_BASE = (
  import.meta.env.VITE_API_BASE_URL ||
  import.meta.env.VITE_API_URL ||
  "http://127.0.0.1:8000"
).replace(/\/+$/, "");


const SETTINGS_API_BASE = (
  import.meta.env.VITE_API_BASE_URL ||
  import.meta.env.VITE_API_URL ||
  "http://127.0.0.1:8000"
).replace(/\/+$/, "");

async function authJsonRequest(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (options.body && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  const response = await fetch(`${SETTINGS_API_BASE}${path}`, {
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
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }

  return response.json();
}

export function updateProfile({ fullName }) {
  return authJsonRequest("/api/auth/me", {
    method: "PATCH",
    body: JSON.stringify({ full_name: fullName }),
  });
}

export function changePassword({ currentPassword, newPassword }) {
  return authJsonRequest("/api/auth/change-password", {
    method: "POST",
    body: JSON.stringify({
      current_password: currentPassword,
      new_password: newPassword,
    }),
  });
}

export function exportAccountData() {
  return authJsonRequest("/api/auth/me/export");
}

export function deleteAccount({ password }) {
  return authJsonRequest("/api/auth/me", {
    method: "DELETE",
    body: JSON.stringify({ password }),
  });
}
function extractErrorDetail(body, fallback) {
  if (!body) return fallback;
  if (typeof body.detail === "string") return body.detail;
  if (Array.isArray(body.detail) && body.detail[0]?.msg) {
    return body.detail[0].msg;
  }
  return fallback;
}

async function authRequest(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
  });
  let body = null;
  try {
    body = await res.json();
  } catch {
    body = null;
  }
  if (!res.ok) {
    const err = new Error(extractErrorDetail(body, `Request failed (${res.status})`));
    err.status = res.status;
    throw err;
  }
  return body;
}

export function getCurrentUser() {
  return authRequest("/api/auth/me", { method: "GET" });
}

export function registerUser({ email, password, fullName }) {
  return authRequest("/api/auth/register", {
    method: "POST",
    body: JSON.stringify({
      email: email.trim(),
      password,
      full_name: (fullName || "").trim(),
    }),
  });
}

export function loginUser({ email, password }) {
  return authRequest("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({
      email: email.trim(),
      password,
    }),
  });
}

export function logoutUser() {
  return authRequest("/api/auth/logout", { method: "POST" });
}