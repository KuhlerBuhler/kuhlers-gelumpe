import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium } from "playwright";
import { startAccountPreview } from "../../tools/serve-account-preview.mjs";

test("localhost preview keeps an HttpOnly Secure session across reload and reopening, then clears logout", async () => {
  const token = "a".repeat(64), requestId = "b".repeat(64), secret = "c".repeat(64);
  const profile = { expires_at: new Date(Date.now() + 30 * 24 * 60 * 60 * 1000).toISOString(), user: { id: "123456789012345678", display_name: "Preview User", avatar_url: "" }, permissions: { admin: true, moderator: false } };
  const calls = [];
  let active = false;
  const cookie = `__Host-blechtribe_session=${token}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=2592000`;
  const clear = "__Host-blechtribe_session=; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=0";
  const server = await startAccountPreview(0, { fetch: async (url, options) => {
    const path = new URL(url).pathname;
    calls.push(path);
    assert.equal(options.headers.Origin, "https://gelumpe.morgenschiss.de");
    const reply = (data, status = 200, setCookie) => new Response(status === 204 ? null : JSON.stringify(data), { status, headers: { "Content-Type": "application/json", ...(setCookie ? { "Set-Cookie": setCookie } : {}) } });
    if (path.endsWith("/auth/start")) { assert.deepEqual(JSON.parse(options.body), { mode: "cookie" }); return reply({ request_id: requestId, poll_secret: secret, login_url: `https://morgenschiss.de/api/blechtribe/login?ticket=${requestId}`, expires_in: 300, interval: 2 }); }
    if (path.endsWith("/auth/poll")) { active = true; return reply(profile, 200, cookie); }
    if (path.endsWith("/session")) return active && options.headers.Cookie === `__Host-blechtribe_session=${token}` ? reply(profile) : reply({ error: "unauthorized" }, 401, clear);
    if (path.endsWith("/logout")) { active = false; return reply(null, 204, clear); }
    if (path.endsWith("/auth/cancel")) { active = false; return reply(null, 204, clear); }
    throw new Error("unexpected upstream route");
  } });
  const url = `http://localhost:${server.address().port}/#account`;
  const browser = await chromium.launch({ channel: process.env.E2E_CHANNEL || "chrome" });
  let context;
  async function configure(options = {}) {
    const ctx = await browser.newContext(options);
    await ctx.addInitScript(() => localStorage.setItem("cee.settings", JSON.stringify({ autoConnect: false })));
    await ctx.route("https://**/*", route => route.fulfill({ status: 200, contentType: "text/html", body: "<p>Simulated external provider</p>" }));
    return ctx;
  }
  try {
    context = await configure();
    const page = await context.newPage();
    await page.goto(url);
    await page.locator("#cee-account-login").waitFor();
    await page.click("#cee-account-login");
    await page.locator("#cee-account-continue").waitFor();
    await page.click("#cee-account-continue");
    await page.locator("#cee-account-name").waitFor();
    const cookies = await context.cookies(url);
    const saved = cookies.find(item => item.name === "__Host-blechtribe_session");
    assert.ok(saved && saved.httpOnly && saved.secure && saved.domain === "localhost");
    assert.equal(await page.evaluate(() => document.cookie.includes("__Host-blechtribe_session")), false);
    assert.equal(await page.evaluate(value => Object.values(localStorage).some(entry => entry.includes(value)) || Object.values(sessionStorage).some(entry => entry.includes(value)), token), false);
    await page.reload();
    await page.locator("#cee-account-name").waitFor();
    const second = await context.newPage();
    await second.goto(url);
    await second.locator("#cee-account-name").waitFor();
    const state = await context.storageState();
    await context.close();
    context = await configure({ storageState: state });
    const reopened = await context.newPage();
    await reopened.goto(url);
    await reopened.locator("#cee-account-name").waitFor();
    await reopened.click("#cee-account-logout");
    await reopened.locator("#cee-account-login").waitFor();
    await reopened.reload();
    await reopened.locator("#cee-account-login").waitFor();
    assert.equal(await reopened.locator("#cee-account-name").count(), 0);
    assert.equal(calls.filter(path => path.endsWith("/auth/start")).length, 1);

  } finally { await context?.close(); await browser.close(); await new Promise(resolve => server.close(resolve)); }

});
