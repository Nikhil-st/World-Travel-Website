// Tiny API client: JWT in memory + refresh token in sessionStorage, transparent refresh on 401.
const BASE = "/api/v1";
let access = null;

export function isLoggedIn() {
  return !!sessionStorage.getItem("refresh");
}

export async function login(username, password) {
  const res = await fetch(`${BASE}/auth/token/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  if (!res.ok) throw new Error("Invalid username or password");
  const data = await res.json();
  access = data.access;
  sessionStorage.setItem("refresh", data.refresh);
}

export function logout() {
  access = null;
  sessionStorage.removeItem("refresh");
}

async function refresh() {
  const token = sessionStorage.getItem("refresh");
  if (!token) throw new Error("Session expired");
  const res = await fetch(`${BASE}/auth/refresh/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh: token }),
  });
  if (!res.ok) {
    logout();
    throw new Error("Session expired");
  }
  const data = await res.json();
  access = data.access;
  if (data.refresh) sessionStorage.setItem("refresh", data.refresh);
}

export async function api(path, { method = "GET", body, params } = {}) {
  if (!access) await refresh();
  const url = new URL(BASE + path, location.origin);
  if (params) Object.entries(params).forEach(([k, v]) => v !== "" && v != null && url.searchParams.set(k, v));
  const doFetch = () =>
    fetch(url, {
      method,
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${access}` },
      body: body ? JSON.stringify(body) : undefined,
    });
  let res = await doFetch();
  if (res.status === 401) {
    await refresh();
    res = await doFetch();
  }
  const data = res.status === 204 ? null : await res.json();
  if (!res.ok) {
    const err = new Error(data?.error?.message || "Request failed");
    err.details = data?.error?.details;
    throw err;
  }
  return data;
}
