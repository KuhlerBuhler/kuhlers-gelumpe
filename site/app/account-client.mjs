import { PROFILE_ID, validProfile, validProfileDraft } from "../../src/account-profile.mjs";
import { accountReady } from "../../src/account-config.mjs";
import { nativeAccountStorage } from "./account-storage.mjs";

const OPAQUE = /^[a-f0-9]{64}$/;
const failure = code => new Error(code);
function sleep(ms, signal) {
  return new Promise((resolve, reject) => {
    if (signal.aborted) { reject(failure("cancelled")); return; }
    const abort = () => { clearTimeout(timer); reject(failure("cancelled")); };
    const timer = setTimeout(() => { signal.removeEventListener("abort", abort); resolve(); }, ms);
    signal.addEventListener("abort", abort, { once: true });
  });
}

export function createAccountClient({ config = {}, scope = globalThis, storage = nativeAccountStorage(scope), fetch: send = scope.fetch?.bind(scope), now = () => Date.now(), wait = sleep } = {}) {
  const native = !!storage || !!scope.__TAURI__ || !!scope.__GELUMPE_MOBILE;
  let requestBase = config.apiBase;
  let proxyValid = true;
  if (config.requestBase !== undefined) {
    try {
      const origin = new URL(scope.location.origin);
      proxyValid = !native && config.requestBase === "/api/blechtribe" && ["localhost", "127.0.0.1", "[::1]"].includes(origin.hostname)
        && ["http:", "https:"].includes(origin.protocol);
      requestBase = `${origin.origin}/api/blechtribe`;
    } catch { proxyValid = false; }
  }
  const available = accountReady(config) && proxyValid && (!native || !!storage);
  const visitorAvailable = accountReady({ ...config, enabled: true }) && proxyValid;
  let flow = null, auth = null, bearer = null, epoch = 0, restoring = null, pendingCancel = null, restoreController = null;
  let storeTail = Promise.resolve(), cleanupTail = Promise.resolve(), revokeTail = Promise.resolve();
  function withStore(run) {
    const result = storeTail.catch(() => {}).then(run);
    storeTail = result.catch(() => {});
    return result;
  }
  async function storeCall(method, value) {
    try { return await storage[method](value); } catch { throw failure("storage_unavailable"); }
  }
  async function request(path, { method = "GET", body, token, signal, visitor = false } = {}) {
    if (!(visitor ? visitorAvailable : available) || !send) throw failure("unavailable");
    const controller = new AbortController();
    const abort = () => controller.abort();
    if (signal?.aborted) throw failure("cancelled");
    signal?.addEventListener("abort", abort, { once: true });
    const timer = setTimeout(abort, 8000);
    try {
      const headers = { Accept: "application/json" };
      if (body !== undefined) headers["Content-Type"] = "application/json";
      if (native && token) headers.Authorization = `Bearer ${token}`;
      const response = await send(`${requestBase}${path}`, {
        method, headers, body: body === undefined ? undefined : JSON.stringify(body),
        credentials: native || visitor ? "omit" : "include", cache: "no-store", redirect: "error", referrerPolicy: "no-referrer", signal: controller.signal,
      });
      if (signal?.aborted) throw failure("cancelled");
      if (!response.ok) throw failure(({ 401: "unauthorized", 403: "denied", 404: "not_found", 410: "expired", 503: "unavailable" })[response.status] ?? "failed");
      return { status: response.status, data: response.status === 204 ? null : await response.json() };
    } finally { clearTimeout(timer); signal?.removeEventListener("abort", abort); }
  }
  function validSession(data) {
    if (!data || typeof data.expires_at !== "string" || !Number.isFinite(Date.parse(data.expires_at)) || Date.parse(data.expires_at) <= now()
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
  function snapshot(data) { return structuredClone({ expires_at: data.expires_at, user: data.user, permissions: data.permissions }); }
  function session() {
    if (auth && Date.parse(auth.expires_at) <= now()) auth = null;
    return auth ? snapshot(auth) : null;
  }
  function cleanup(grant) {
    pendingCancel = grant;
    const result = cleanupTail.catch(() => {}).then(async () => {
      await request("/auth/cancel", { method: "POST", body: { request_id: grant.request_id, poll_secret: grant.poll_secret } });
      if (pendingCancel === grant) pendingCancel = null;
    });
    cleanupTail = result;
    return result;
  }
  function cancel() {
    epoch++; restoreController?.abort();
    const current = flow; flow = null; current?.controller.abort();
    const grant = current?.grant ?? pendingCancel;
    return grant ? cleanup(grant) : cleanupTail;
  }
  async function begin() {
    const priorRestore = restoring, cancelled = cancel(), stamp = epoch;
    await cancelled; await priorRestore?.catch(() => {}); await revokeTail;
    if (stamp !== epoch) throw failure("cancelled");
    const current = { controller: new AbortController(), grant: null, polling: false, stamp };
    flow = current;
    try {
      const { data } = await request("/auth/start", { method: "POST", body: native ? {} : { mode: "cookie" }, signal: current.controller.signal });
      if (flow !== current) throw failure("cancelled");
      if (!OPAQUE.test(data?.request_id ?? "") || !OPAQUE.test(data?.poll_secret ?? "")
        || data.login_url !== `${config.apiBase}/login?ticket=${encodeURIComponent(data.request_id)}`
        || !Number.isInteger(data.expires_in) || data.expires_in < 1 || data.expires_in > 300
        || !Number.isInteger(data.interval) || data.interval < 1 || data.interval > 10) throw failure("invalid_response");
      current.grant = { ...data, deadline: now() + data.expires_in * 1000 };
      return { login_url: data.login_url };
    } catch (error) { if (flow === current) { flow = null; current.controller.abort(); } throw error; }
  }
  async function complete() {
    const current = flow;
    if (!current?.grant || current.polling) throw failure("no_login");
    current.polling = true;
    const { request_id, poll_secret, deadline, interval } = current.grant;
    try {
      while (now() < deadline) {
        const { status, data } = await request("/auth/poll", { method: "POST", body: { request_id, poll_secret }, signal: current.controller.signal });
        if (flow !== current) throw failure("cancelled");
        if (status === 202) { await wait(interval * 1000, current.controller.signal); continue; }
        if (now() >= deadline) throw failure("expired");
        if (!validSession(data) || (native ? !OPAQUE.test(data.token ?? "") : data.token !== undefined)) throw failure("invalid_response");
        let verified = data;
        if (native) {
          await withStore(async () => {
            if (flow !== current) throw failure("cancelled");
            try { await storeCall("save", { token: data.token, api_base: config.apiBase, expires_at: data.expires_at }); }
            catch (error) { await storeCall("clear").catch(() => {}); throw error; }
            if (flow !== current) { await storeCall("clear"); throw failure("cancelled"); }
          });
        } else {
          try { verified = (await request("/session", { signal: current.controller.signal })).data; }
          catch (error) { if (error.message === "unauthorized") throw failure("persistence_unavailable"); throw error; }
          if (!validSession(verified)) throw failure("invalid_response");
        }
        if (flow !== current) throw failure("cancelled");
        auth = snapshot(verified); bearer = native ? data.token : null;
        flow = null; current.controller.abort();
        return session();
      }
      throw failure("expired");
    } catch (error) {
      if (flow === current) await cancel().catch(() => {});
      throw error;
    }
  }
  function restore() {
    if (!available || flow) return Promise.resolve(session());
    if (restoring) return restoring;
    const stamp = epoch, priorRevocation = revokeTail, controller = new AbortController();
    restoreController = controller;
    const work = (async () => {
      if (pendingCancel) await cleanup(pendingCancel); else await cleanupTail;
      await priorRevocation;
      if (stamp !== epoch) return session();
      let record = null;
      if (native) {
        record = await withStore(() => storeCall("load"));
        if (stamp !== epoch) return session();
        if (!record || record.api_base !== config.apiBase || !OPAQUE.test(record.token ?? "") || !Number.isFinite(Date.parse(record.expires_at)) || Date.parse(record.expires_at) <= now()) {
          if (record) await withStore(() => storeCall("clear"));
          auth = null; bearer = null; return null;
        }
        bearer = record.token;
      }
      try {
        const { data } = await request("/session", { token: record?.token, signal: controller.signal });
        if (stamp !== epoch) return session();
        if (!validSession(data) || data.token !== undefined) throw failure("invalid_response");
        auth = snapshot(data); return session();
      } catch (error) {
        if (stamp !== epoch) return session();
        if (error.message !== "unauthorized") throw error;
        if (native) await withStore(() => storeCall("clear"));
        auth = null; bearer = null; return null;
      }
    })();
    const result = work.finally(() => {
      if (restoring === result) restoring = null;
      if (restoreController === controller) restoreController = null;
    });
    restoring = result;
    return result;
  }
  async function refresh() {
    const hadSession = !!session(), restored = await restore();
    if (hadSession && !restored) throw failure("unauthorized");
    return restored;
  }
  function revoke(path, method) {
    const cancelled = cancel();
    const currentAuth = auth, currentBearer = bearer;
    const work = revokeTail.catch(() => {}).then(async () => {
      await cancelled;
      let token = currentBearer;
      if (native && !token) {
        const record = await withStore(() => storeCall("load"));
        if (record?.api_base === config.apiBase && OPAQUE.test(record.token ?? "")) token = record.token;
      }
      if (!native || token) {
        try { await request(path, { method, token }); }
        catch (error) { if (error.message !== "unauthorized") throw error; }
      }
      if (native) await withStore(() => storeCall("clear"));
      if (auth === currentAuth) { auth = null; bearer = null; }
    });
    revokeTail = work.catch(() => {});
    return work;
  }
  async function ownProfile(id, body) {
    await revokeTail;
    const stamp = epoch;
    if (!id || session()?.user.id !== id) throw failure("unauthorized");
    if (body !== undefined && !validProfileDraft(body)) throw failure("invalid_request");
    const { data } = await request("/profile", { method: body === undefined ? "GET" : "POST", body, token: bearer });
    if (stamp !== epoch || session()?.user.id !== id) throw failure("unauthorized");
    if (!validProfile(data) || body !== undefined && data.profile_id === null) throw failure("invalid_response");
    return data;
  }
  async function visitorProfile(id) {
    if (typeof id !== "string" || !PROFILE_ID.test(id)) throw failure("not_found");
    const { data } = await request(`/profiles/${id}`, { visitor: true });
    if (!validProfile(data, true) || data.visibility === "public" && data.profile_id !== id) throw failure("invalid_response");
    return data.visibility === "private" ? { display_name: data.display_name, visibility: "private" } : data;
  }
  return { available: () => available, begin, complete, cancel, session, restore, refresh, ownProfile, visitorProfile,
    logout: () => revoke("/logout", "POST"), deleteAccount: () => revoke("/account", "DELETE") };
}
