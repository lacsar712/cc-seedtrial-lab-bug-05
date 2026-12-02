const TOKEN_KEY = "seedtrial_token";
const SESSION_KEY = "seedtrial_session_id";

export function getToken() {
  return localStorage.getItem(TOKEN_KEY) || "";
}
export function setToken(t) {
  localStorage.setItem(TOKEN_KEY, t || "");
}
export function clearToken() {
  localStorage.removeItem(TOKEN_KEY);
}

/**
 * 浏览器级稳定会话号（seedtrial-bugfix-05 并发修段）：
 * 每个浏览器一份，随 X-Session-Id 上送，后端把锁持锁人记为
 * `<user>#<session>`，使「空桩发证互斥」两路会话可严格区分；
 * 不带该头的旧调用仍回退为用户名（保持现网兼容）。
 */
export function getSessionId() {
  let sid = "";
  try {
    sid = localStorage.getItem(SESSION_KEY) || "";
    if (!sid) {
      sid = "web-" + Date.now().toString(16) + "-" + Math.random().toString(16).slice(2, 10);
      localStorage.setItem(SESSION_KEY, sid);
    }
  } catch {
    sid = "web-anon-" + Math.random().toString(16).slice(2, 10);
  }
  return sid;
}

async function request(path, opts = {}) {
  const headers = Object.assign(
    { "Content-Type": "application/json", "X-Session-Id": getSessionId() },
    opts.headers || {}
  );
  const tok = getToken();
  if (tok) headers.Authorization = `Bearer ${tok}`;
  const res = await fetch(path, { ...opts, headers });
  const text = await res.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = { raw: text }; }
  if (!res.ok) {
    const detail = (data && (data.detail || data.message)) || res.statusText;
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return data;
}

export const api = {
  get: (p) => request(p),
  post: (p, body) => request(p, { method: "POST", body: JSON.stringify(body || {}) }),
  login: (username, password) => request("/api/auth/login", { method: "POST", body: JSON.stringify({ username, password }) }),
};
