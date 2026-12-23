import { test } from "node:test";
import assert from "node:assert/strict";
import { createAccountClient } from "../site/app/account-client.mjs";
const apiBase = "https://morgenschiss.de/api/blechtribe";
const config = { enabled: true, apiBase };
const now = () => Date.parse("2026-12-12T12:00:00Z");
const token = "c".repeat(64), request_id = "a".repeat(64), poll_secret = "b".repeat(64);
const grant = { request_id, poll_secret, login_url: `${apiBase}/login?ticket=${request_id}`, expires_in: 300, interval: 2 };
const profile = { expires_at: "2027-01-11T12:00:00Z", user: { id: "647428371579666433", display_name: "Owner", avatar_url: "" }, permissions: { admin: true, moderator: false } };
function vault(record = null) {
  return { record, async load() { return this.record && structuredClone(this.record); }, async save(next) { this.record = structuredClone(next); }, async clear() { this.record = null; } };
}
function client(replies, storage = null, extra = {}) {
  const requests = [];
  const account = createAccountClient({ config, storage, scope: { location: { origin: "https://gelumpe.morgenschiss.de" } }, now, wait: async () => {}, fetch: async (url, options) => {
    requests.push({ url, ...options });
    const reply = replies.shift();
    assert.ok(reply, `unexpected ${url}`);
    if (reply instanceof Error) throw reply;
    return { status: reply.status ?? 200, ok: (reply.status ?? 200) < 400, json: async () => reply.body };
  }, ...extra });
  return { account, requests };
}

test("browser restores a server-verified cookie session without an OAuth flow or JS credential", async () => {
  const { account, requests } = client([{ body: profile }]);
  assert.equal(typeof account.restore, "function");
  await account.restore();
  assert.equal(account.session().permissions.admin, true);
  assert.equal(requests[0].url, `${apiBase}/session`);
  assert.equal(requests[0].credentials, "include");
  assert.equal(requests[0].headers.Authorization, undefined);
  assert.equal("token" in account.session(), false);
});

test("browser completion requests cookie mode and confirms persistence with the server", async () => {
  const { account, requests } = client([{ body: grant }, { body: profile }, { body: profile }]);
  await account.begin(); await account.complete();
  assert.deepEqual(JSON.parse(requests[0].body), { mode: "cookie" });
  assert.equal(requests[2].url, `${apiBase}/session`);
  assert.ok(requests.every(r => r.credentials === "include" && !r.headers.Authorization));
});

test("a blocked browser cookie never falsely appears as a persistent login", async () => {
  const { account } = client([{ body: grant }, { body: profile }, { status: 401 }, { status: 204 }]);
  await account.begin();
  await assert.rejects(account.complete(), /persistence_unavailable/);
  assert.equal(account.session(), null);
});

test("native credential survives a new client and restores roles only from the server", async () => {
  const storage = vault();
  const first = client([{ body: grant }, { body: { ...profile, token } }], storage);
  await first.account.begin(); await first.account.complete();
  assert.deepEqual(storage.record, { token, api_base: apiBase, expires_at: profile.expires_at });
  assert.equal("permissions" in storage.record, false);
  const second = client([{ body: { ...profile, permissions: { admin: false, moderator: false } } }], storage);
  await second.account.restore();
  assert.equal(second.account.session().permissions.admin, false);
  assert.equal(second.requests[0].headers.Authorization, `Bearer ${token}`);
  assert.equal(second.requests[0].credentials, "omit");
});

test("foreign API credentials and expired native records are removed without transmission", async () => {
  for (const record of [{ token, api_base: "https://other.invalid/api/blechtribe", expires_at: profile.expires_at }, { token, api_base: apiBase, expires_at: "2026-01-01T00:00:00Z" }]) {
    const storage = vault(record), { account, requests } = client([], storage);
    await account.restore();
    assert.equal(storage.record, null);
    assert.equal(requests.length, 0);
  }
});

test("temporary network failure preserves native credential while revocation removes it", async () => {
  const record = { token, api_base: apiBase, expires_at: profile.expires_at }, storage = vault(record);
  const { account } = client([new Error("offline"), { status: 401 }], storage);
  await assert.rejects(account.restore(), /offline/);
  assert.deepEqual(storage.record, record);
  await account.restore();
  assert.equal(storage.record, null);
  assert.equal(account.session(), null);
});

test("successful logout clears native storage and a new client stays logged out", async () => {
  const storage = vault({ token, api_base: apiBase, expires_at: profile.expires_at });
  const { account } = client([{ body: profile }, { status: 204 }], storage);
  await account.restore(); await account.logout();
  assert.equal(storage.record, null);
  const next = client([], storage); await next.account.restore(); assert.equal(next.requests.length, 0);
});

test("secure-store failure cannot fall back to plaintext or leave a successful login", async () => {
  const storage = vault(); storage.save = async () => { throw new Error("locked vault"); };
  const { account, requests } = client([{ body: grant }, { body: { ...profile, token } }, { status: 204 }], storage);
  await account.begin();
  await assert.rejects(account.complete(), /storage_unavailable/);
  assert.equal(account.session(), null);
  assert.equal(requests.at(-1).url, `${apiBase}/auth/cancel`);
});

test("a late restore cannot sign a user in after logout", async () => {
  let finish;
  const storage = vault({ token, api_base: apiBase, expires_at: profile.expires_at });
  let calls = 0;
  const { account } = client([], storage, { fetch: async () => {
    calls++;
    if (calls === 1) return new Promise(resolve => { finish = () => resolve({ status: 200, ok: true, json: async () => profile }); });
    return { status: 204, ok: true };
  } });
  const restoring = account.restore();
  while (!finish) await new Promise(resolve => setImmediate(resolve));
  await account.logout(); finish(); await restoring;
  assert.equal(account.session(), null);
  assert.equal(storage.record, null);
});

test("local cookie relay is restricted to the same loopback origin and browser mode", async () => {
  const local = client([{ body: profile }], null, { config: { ...config, requestBase: "/api/blechtribe" }, scope: { location: { origin: "http://localhost:9000" } } });
  await local.account.restore(); assert.equal(local.requests[0].url, "http://localhost:9000/api/blechtribe/session");
  const foreign = client([], null, { config: { ...config, requestBase: "https://evil.invalid" } });
  assert.equal(foreign.account.available(), false);
  const publicRelay = client([], null, { config: { ...config, requestBase: "/api/blechtribe" } });
  assert.equal(publicRelay.account.available(), false);
});

test("a new login waits for an older cookie response before starting", async () => {
  let finish, started = false;
  const { account } = client([], null, { fetch: async url => {
    if (url.endsWith("/session")) return new Promise(resolve => { finish = () => resolve({ status: 401, ok: false }); });
    started = true;
    return { status: 200, ok: true, json: async () => grant };
  } });
  const restoring = account.restore();
  while (!finish) await new Promise(resolve => setImmediate(resolve));
  const beginning = account.begin();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(started, false);
  finish(); await restoring; await beginning;
  assert.equal(started, true);
});

test("native profile saves use the restored bearer and visitor reads never send credentials", async () => {
  const storage = vault({ token, api_base: apiBase, expires_at: profile.expires_at });
  const draft = { visibility: "private", bio: "Private draft", links: [] };
  const id = "a".repeat(32);
  const privateResponse = { display_name: "Owner", visibility: "private", bio: "Do not render" };
  const { account, requests } = client([
    { body: profile },
    { body: { ...draft, profile_id: id, display_name: "Owner", avatar_url: "" } },
    { body: privateResponse },
  ], storage);
  await account.restore();
  await assert.rejects(account.ownProfile("123456789012345678", draft), /unauthorized/);
  const saved = await account.ownProfile(profile.user.id, draft);
  assert.equal(saved.profile_id, id);
  assert.equal(requests[1].headers.Authorization, `Bearer ${token}`);
  assert.equal(requests[1].credentials, "omit");
  assert.deepEqual(JSON.parse(requests[1].body), draft);
  assert.deepEqual(await account.visitorProfile(id), { display_name: "Owner", visibility: "private" });
  assert.equal(requests[2].headers.Authorization, undefined);
  assert.equal(requests[2].credentials, "omit");
});

test("visitor profiles work with account login disabled and reject mismatched profile IDs", async () => {
  const id = "a".repeat(32);
  const { account, requests } = client([
    { body: { profile_id: "b".repeat(32), display_name: "Elsewhere", visibility: "public", bio: "", links: [] } },
  ], null, { config: { ...config, enabled: false } });
  assert.equal(account.available(), false);
  await assert.rejects(account.visitorProfile("bad-id"), /not_found/);
  await assert.rejects(account.visitorProfile(id), /invalid_response/);
  assert.equal(requests.length, 1);
  assert.equal(requests[0].credentials, "omit");
});
