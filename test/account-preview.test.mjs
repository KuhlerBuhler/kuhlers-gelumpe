import { test, afterEach } from "node:test";
import assert from "node:assert/strict";
import { request } from "node:http";
import { startAccountPreview } from "../tools/serve-account-preview.mjs";

const open = new Set();
afterEach(async () => { await Promise.all([...open].map(server => new Promise(resolve => server.close(resolve)))); open.clear(); });
async function fixture(upstream = async () => new Response(JSON.stringify({ user: { id: "123456789012345678" } }), { headers: { "content-type": "application/json" } })) {
  const requests = [];
  const server = await startAccountPreview(0, { fetch: async (url, options) => { requests.push({ url, options }); return upstream(url, options); } });
  open.add(server);
  const port = server.address().port;
  const origin = `http://localhost:${port}`;
  async function send(path, { method = "GET", body, headers = {}, origin: from = origin } = {}) {
    return new Promise((ok, fail) => {
      const outgoing = request({ hostname: "127.0.0.1", port, path, method, headers: { Host: `localhost:${port}`, ...(from ? { Origin: from } : {}), ...headers } }, response => {
        const chunks = [];
        response.on("data", chunk => chunks.push(chunk));
        response.on("end", () => {
          const bytes = Buffer.concat(chunks), incoming = new Headers();
          for (let i = 0; i < response.rawHeaders.length; i += 2) incoming.append(response.rawHeaders[i], response.rawHeaders[i + 1]);
          ok(new Response(bytes.length ? bytes : null, { status: response.statusCode, headers: incoming }));
        });
      });
      outgoing.on("error", fail);
      outgoing.end(body === undefined ? undefined : JSON.stringify(body));
    });
  }
  return { server, requests, send, origin };
}
const BASE = "/api/blechtribe", TOKEN = "a".repeat(64);

test("account preview serves an HTTP-only config override and leaves checked-in config untouched", async () => {
  const h = await fixture();
  const response = await h.send("/app/account-config.mjs");
  assert.equal(response.status, 200);
  const source = await response.text();
  assert.match(source, /enabled.*true/);
  assert.match(source, /https:\/\/morgenschiss\.de\/api\/blechtribe/);
  assert.match(source, /requestBase.*\/api\/blechtribe/);
  assert.equal(response.headers.get("cache-control"), "no-store");
  assert.equal((await h.send("/")).status, 200);
  assert.equal(h.requests.length, 0);
});

test("account relay fixes the upstream origin and forwards only its one valid session cookie", async () => {
  const h = await fixture(async () => new Response(JSON.stringify({ user: { id: "123456789012345678" } }), { headers: { "Content-Type": "application/json", "Set-Cookie": `__Host-blechtribe_session=${TOKEN}; Path=/; HttpOnly; Secure; SameSite=Lax` } }));
  const response = await h.send(`${BASE}/session`, { headers: { Cookie: `other=private; __Host-blechtribe_session=${TOKEN}` } });
  assert.equal(response.status, 200);
  assert.equal(h.requests[0].url, "https://morgenschiss.de/api/blechtribe/session");
  assert.equal(h.requests[0].options.headers.Origin, "https://gelumpe.morgenschiss.de");
  assert.equal(h.requests[0].options.headers.Cookie, `__Host-blechtribe_session=${TOKEN}`);
  assert.equal(h.requests[0].options.headers.Authorization, undefined);
  assert.equal(h.requests[0].options.redirect, "error");
  assert.match(response.headers.get("set-cookie"), /HttpOnly/);
  assert.match(response.headers.get("set-cookie"), /Secure/);
  assert.equal(response.headers.get("access-control-allow-origin"), null);
});

test("account preview rejects foreign hosts, origins and credential-bearing native requests", async () => {
  const h = await fixture();
  for (const [path, options] of [
    ["/", { headers: { Host: "evil.test" } }],
    [`${BASE}/session`, { origin: "https://evil.test" }],
    [`${BASE}/auth/start`, { method: "POST", origin: null, body: { mode: "cookie" } }],
    [`${BASE}/auth/start`, { method: "POST", body: {} }],
    [`${BASE}/session`, { headers: { Authorization: `Bearer ${TOKEN}` } }],
    [`${BASE}/session`, { headers: { Cookie: "__Host-blechtribe_session=bad" } }],
    [`${BASE}/session`, { headers: { Cookie: `__Host-blechtribe_session=${TOKEN}; __Host-blechtribe_session=${TOKEN}` } }],
  ]) assert.ok([400, 403].includes((await h.send(path, options)).status));
  assert.equal(h.requests.length, 0);
});

test("relay allows only bounded cookie account operations and never provider login/callback", async () => {
  const h = await fixture();
  for (const path of [`${BASE}/login?ticket=x`, `${BASE}/callback?code=x`, `${BASE}/session?token=x`, `${BASE}/unknown`]) assert.equal((await h.send(path)).status, 404);
  assert.equal((await h.send(`${BASE}/session`, { method: "POST", body: {} })).status, 405);
  assert.equal((await h.send(`${BASE}/auth/poll`, { method: "POST", body: { request_id: "a".repeat(5000), poll_secret: TOKEN } })).status, 413);
  assert.equal(h.requests.length, 0);
  assert.equal((await h.send(`${BASE}/auth/start`, { method: "POST", body: { mode: "cookie" } })).status, 200);
  assert.deepEqual(JSON.parse(h.requests[0].options.body), { mode: "cookie" });
});

test("relay does not expose an upstream token body or weaken an upstream cookie", async () => {
  const tokenBody = await fixture(async () => new Response(JSON.stringify({ token: TOKEN })));
  assert.equal((await tokenBody.send(`${BASE}/auth/poll`, { method: "POST", body: { request_id: TOKEN, poll_secret: TOKEN } })).status, 502);
  const unsafeCookie = await fixture(async () => new Response("{}", { headers: { "Set-Cookie": `__Host-blechtribe_session=${TOKEN}; Path=/; HttpOnly; SameSite=Lax` } }));
  assert.equal((await unsafeCookie.send(`${BASE}/session`)).status, 502);
});

test("profile preview relays only valid owner writes and never forwards cookies for visitors", async () => {
  const h = await fixture();
  const id = "a".repeat(32);
  const cookie = `__Host-blechtribe_session=${TOKEN}`;
  const draft = { visibility: "private", bio: "Beschreibung", links: [{ title: "Musik", url: "https://example.com" }] };
  assert.equal((await h.send(`${BASE}/profile`, { method: "POST", body: { ...draft, owner: id } })).status, 400);
  assert.equal((await h.send(`${BASE}/profile`, { method: "POST", origin: null, body: draft })).status, 403);
  assert.equal((await h.send(`${BASE}/profiles/bad-id`)).status, 404);
  assert.equal((await h.send(`${BASE}/profiles/${id}`, { method: "POST", body: draft })).status, 405);
  assert.equal(h.requests.length, 0);
  assert.equal((await h.send(`${BASE}/profile`, { method: "POST", body: draft, headers: { Cookie: cookie } })).status, 200);
  assert.equal(h.requests[0].options.headers.Cookie, cookie);
  assert.deepEqual(JSON.parse(h.requests[0].options.body), draft);
  assert.equal((await h.send(`${BASE}/profiles/${id}`, { headers: { Cookie: cookie } })).status, 200);
  assert.equal(h.requests[1].options.headers.Cookie, undefined);
});
