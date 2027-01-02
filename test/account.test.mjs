import { test } from "node:test";
import assert from "node:assert/strict";
import { accountReady, accountConfigFromEnv } from "../src/account-config.mjs";
import { createAccountClient } from "../site/app/account-client.mjs";

const base = "https://morgenschiss.de/api/blechtribe";
const config = { enabled: true, apiBase: base };
const id = "a".repeat(64), secret = "b".repeat(64), token = "c".repeat(64);
const grant = { request_id: id, poll_secret: secret, login_url: `${base}/login?ticket=${id}`, expires_in: 300, interval: 2 };
const session = { token, expires_at: "2026-12-10T12:00:00Z", user: { id: "1563936335411019856", display_name: "Creator", avatar_url: "" }, permissions: { admin: false, moderator: true } };
function memoryVault() {
  let value = null;
  return { load: async () => structuredClone(value), save: async record => { value = structuredClone(record); }, clear: async () => { value = null; } };
}
function fixture(replies = []) {
  const requests = [];
  let time = Date.parse("2026-12-10T11:00:00Z");
  const client = createAccountClient({ config, storage: memoryVault(), now: () => time, wait: async ms => { time += ms; }, fetch: async (url, options) => {
    requests.push({ url, ...options });
    const next = replies.shift();
    assert.ok(next, `unexpected request ${url}`);
    if (next instanceof Error) throw next;
    return { status: next.status ?? 200, ok: (next.status ?? 200) < 400, json: async () => next.body };
  } });
  return { client, requests };
}

test("account builds stay disabled unless an HTTPS API is explicitly configured", () => {
  assert.equal(accountReady(accountConfigFromEnv({})), false);
  assert.equal(accountReady(config), true);
  for (const apiBase of ["http://example.org/api/blechtribe", "https://u:p@example.org/api/blechtribe", `${base}?token=x`, "https://example.org/other"]) assert.equal(accountReady({ ...config, apiBase }), false);
});

test("disabled account never sends requests", async () => {
  let calls = 0;
  const client = createAccountClient({ config: {}, fetch: () => calls++ });
  await assert.rejects(client.begin(), /unavailable/);
  assert.equal(calls, 0);
});

test("polling hands over a session once and sends bearer only to the configured API", async () => {
  const { client, requests } = fixture([{ body: grant }, { status: 202, body: { status: "pending" } }, { body: session }, { body: { ...session, token: undefined } }, { status: 204 }]);
  assert.equal((await client.begin()).login_url, grant.login_url);
  assert.equal(client.session(), null);
  await client.complete();
  assert.deepEqual(client.session().permissions, { admin: false, moderator: true });
  assert.equal("token" in client.session(), false);
  await client.refresh();
  assert.equal(requests.at(-1).headers.Authorization, `Bearer ${token}`);
  assert.ok(requests.every(r => r.credentials === "omit" && r.redirect === "error"));
  assert.equal(requests[0].headers.Authorization, undefined);
  assert.deepEqual(JSON.parse(requests[1].body), { request_id: id, poll_secret: secret });
  await assert.rejects(client.complete(), /no_login/);
  await client.logout();
  assert.equal(client.session(), null);
  assert.equal(requests.at(-1).url, `${base}/logout`);
});

test("untrusted login destinations and incomplete privilege claims are rejected", async () => {
  const { client } = fixture([{ body: { ...grant, login_url: "https://attacker.invalid/" } }]);
  await assert.rejects(client.begin(), /invalid_response/);
  const second = fixture([{ body: grant }, { body: { ...session, permissions: { admin: "true" } } }, { status: 204 }]).client;
  await second.begin();
  await assert.rejects(second.complete(), /invalid_response/);
  assert.equal(second.session(), null);
});

test("cancelled login cannot install a session and pending grants expire", async () => {
  const first = fixture([{ body: grant }, { status: 204 }]).client;
  await first.begin(); await first.cancel();
  await assert.rejects(first.complete(), /no_login/);
  const second = fixture([{ body: { ...grant, expires_in: 1 } }, { status: 202, body: { status: "pending" } }, { status: 204 }]).client;
  await second.begin();
  await assert.rejects(second.complete(), /expired/);
  assert.equal(second.session(), null);
});

test("logout failures do not falsely claim server revocation, account deletion clears the session", async () => {
  const { client } = fixture([{ body: grant }, { body: session }, new Error("offline"), { status: 204 }]);
  await client.begin(); await client.complete();
  await assert.rejects(client.logout(), /offline/);
  assert.ok(client.session());
  await client.deleteAccount();
  assert.equal(client.session(), null);
});

test("a revoked session cannot keep showing administrator rights", async () => {
  const { client } = fixture([{ body: grant }, { body: { ...session, permissions: { admin: true, moderator: false } } }, { status: 401 }]);
  await client.begin(); await client.complete();
  assert.equal(client.session().permissions.admin, true);
  await assert.rejects(client.refresh(), /unauthorized/);
  assert.equal(client.session(), null);
});

test("an in-flight response arriving after cancellation cannot install a session", async () => {
  let resolvePoll;
  const client = createAccountClient({ config, storage: memoryVault(), now: () => Date.parse("2026-12-10T11:00:00Z"), fetch: async url => {
    if (url.endsWith("/auth/start")) return { status: 200, ok: true, json: async () => grant };
    if (url.endsWith("/auth/cancel")) return { status: 204, ok: true };
    return new Promise(resolve => { resolvePoll = resolve; });
  } });
  await client.begin();
  const completion = client.complete();
  const cancellation = client.cancel();
  resolvePoll({ status: 200, ok: true, json: async () => session });
  await assert.rejects(completion, /cancelled/);
  await cancellation;
  assert.equal(client.session(), null);
});

test("session snapshots cannot change the client's identity or roles", async () => {
  const { client } = fixture([{ body: grant }, { body: session }]);
  await client.begin(); await client.complete();
  const copy = client.session();
  copy.permissions.admin = true; copy.user.id = "999999999999999999";
  assert.equal(client.session().permissions.admin, false);
  assert.equal(client.session().user.id, session.user.id);
});
