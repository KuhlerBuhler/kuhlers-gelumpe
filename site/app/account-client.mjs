import { accountReady } from "../../src/account-config.mjs";

const OPAQUE = /^[A-Za-z0-9_-]{32,128}$/;
const failure = code => new Error(code);
function sleep(ms, signal) {
  return new Promise((resolve, reject) => {
    if (signal.aborted) { reject(failure("cancelled")); return; }
    const abort = () => { clearTimeout(timer); reject(failure("cancelled")); };
    const timer = setTimeout(() => { signal.removeEventListener("abort", abort); resolve(); }, ms);
    signal.addEventListener("abort", abort, { once: true });
  });
}

export function createAccountClient({ config = {}, fetch: send = globalThis.fetch?.bind(globalThis), now = () => Date.now(), wait = sleep } = {}) {
  const available = accountReady(config);
  let flow = null, auth = null;
  function cancel() { flow?.controller.abort(); flow = null; }
  async function request(path, { method = "GET", body, token, signal } = {}) {
    if (!available || !send) throw failure("unavailable");
    const controller = new AbortController();
    const abort = () => controller.abort();
    if (signal?.aborted) throw failure("cancelled");
    signal?.addEventListener("abort", abort, { once: true });
    const timer = setTimeout(abort, 8000);
    try {
      const headers = { Accept: "application/json" };
      if (body !== undefined) headers["Content-Type"] = "application/json";
      if (token) headers.Authorization = `Bearer ${token}`;
      const response = await send(`${config.apiBase}${path}`, {
        method, headers, body: body === undefined ? undefined : JSON.stringify(body),
        credentials: "omit", cache: "no-store", redirect: "error", referrerPolicy: "no-referrer", signal: controller.signal,
      });
      if (signal?.aborted) throw failure("cancelled");
      if (!response.ok) throw failure(({ 401: "unauthorized", 403: "denied", 410: "expired", 503: "unavailable" })[response.status] ?? "failed");
      return { status: response.status, data: response.status === 204 ? null : await response.json() };
    } finally { clearTimeout(timer); signal?.removeEventListener("abort", abort); }
  }
  function validSession(data) {
    if (!data || !Number.isFinite(Date.parse(data.expires_at)) || Date.parse(data.expires_at) <= now()
      || !/^\d{17,20}$/.test(data.user?.id ?? "") || typeof data.user?.display_name !== "string"
      || !data.user.display_name.length || data.user.display_name.length > 80
      || typeof data.permissions?.admin !== "boolean" || typeof data.permissions?.moderator !== "boolean") return false;
    if (data.user.avatar_url !== "") {
      try {
        const avatar = new URL(data.user.avatar_url);
        if (avatar.protocol !== "https:" || avatar.hostname !== "cdn.discordapp.com" || avatar.username || avatar.password) return false;
      } catch { return false; }
    }
    return true;
  }
  function session() {
    if (auth && Date.parse(auth.expires_at) <= now()) auth = null;
    if (!auth) return null;
    return { expires_at: auth.expires_at, user: { ...auth.user }, permissions: { ...auth.permissions } };
  }
  async function begin() {
    cancel();
    const current = { controller: new AbortController(), pending: null, polling: false };
    flow = current;
    try {
      const { data } = await request("/auth/start", { method: "POST", body: {}, signal: current.controller.signal });
      if (flow !== current) throw failure("cancelled");
      if (!OPAQUE.test(data?.request_id ?? "") || !OPAQUE.test(data?.poll_secret ?? "")
        || data.login_url !== `${config.apiBase}/login?ticket=${encodeURIComponent(data.request_id)}`
        || !Number.isInteger(data.expires_in) || data.expires_in < 1 || data.expires_in > 300
        || !Number.isInteger(data.interval) || data.interval < 1 || data.interval > 10) throw failure("invalid_response");
      current.pending = { ...data, deadline: now() + data.expires_in * 1000 };
      return { login_url: data.login_url };
    } catch (error) { if (flow === current) cancel(); throw error; }
  }
  async function complete() {
    const current = flow;
    if (!current?.pending || current.polling) throw failure("no_login");
    current.polling = true;
    const { request_id, poll_secret, deadline, interval } = current.pending;
    try {
      while (now() < deadline) {
        const { status, data } = await request("/auth/poll", { method: "POST", body: { request_id, poll_secret }, signal: current.controller.signal });
        if (flow !== current) throw failure("cancelled");
        if (status === 202) { await wait(interval * 1000, current.controller.signal); continue; }
        if (now() >= deadline) throw failure("expired");
        if (!OPAQUE.test(data?.token ?? "") || !validSession(data)) throw failure("invalid_response");
        auth = { token: data.token, ...structuredClone({ expires_at: data.expires_at, user: data.user, permissions: data.permissions }) };
        return session();
      }
      throw failure("expired");
    } finally { if (flow === current) cancel(); }
  }
  async function refresh() {
    if (!session()) return null;
    const token = auth.token;
    try {
      const { data } = await request("/session", { token });
      if (auth?.token !== token) return session();
      if (!validSession(data)) throw failure("invalid_response");
      auth = { token, ...structuredClone({ expires_at: data.expires_at, user: data.user, permissions: data.permissions }) };
      return session();
    } catch (error) { if (error.message === "unauthorized" && auth?.token === token) auth = null; throw error; }
  }
  async function revoke(path, method) {
    cancel();
    if (!session()) throw failure("unauthorized");
    const token = auth.token;
    await request(path, { method, token });
    if (auth?.token === token) auth = null;
  }
  return { available: () => available, begin, complete, cancel, session, refresh,
    logout: () => revoke("/logout", "POST"), deleteAccount: () => revoke("/account", "DELETE") };
}
