import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { setUp } from "./harness.mjs";

let h;
before(async () => { h = await setUp(); });
after(async () => { await h.tearDown(); });
const base = "https://morgenschiss.de/api/blechtribe";
const id = "a".repeat(64), secret = "b".repeat(64), token = "c".repeat(64);

async function configuredPage({ admin = false, moderator = false, pending = false } = {}) {
  const page = await h.page();
  const requests = [];
  let finish = !pending;
  await page.route("**/app/account-config.mjs", route => route.fulfill({ contentType: "text/javascript", body: `export const ACCOUNT_CONFIG = ${JSON.stringify({ enabled: true, apiBase: base })};` }));
  const profile = { expires_at: new Date(Date.now() + 3600000).toISOString(), user: { id: "1563936335411019856", display_name: "PRIVATE-CREATOR", avatar_url: "" }, permissions: { admin, moderator } };
  await page.context().route(`${base}/**`, async route => {
    const request = route.request(), path = new URL(request.url()).pathname.slice("/api/blechtribe".length);
    requests.push({ path, method: request.method(), body: request.postData(), authorization: request.headers().authorization });
    const headers = { "access-control-allow-origin": "*" };
    if (path === "/login") return route.fulfill({ headers, contentType: "text/html", body: "<!doctype html><title>Discord test login</title>" });
    if (path === "/auth/start") return route.fulfill({ headers, json: { request_id: id, poll_secret: secret, login_url: `${base}/login?ticket=${id}`, expires_in: 300, interval: 1 } });
    if (path === "/auth/poll") return route.fulfill({ headers, status: finish ? 200 : 202, json: finish ? { ...profile, token } : { status: "pending" } });
    if (path === "/session") return route.fulfill({ headers, json: profile });
    if (["/logout", "/account"].includes(path)) return route.fulfill({ headers, status: 204 });
    throw new Error(`unexpected account route ${path}`);
  });
  return { page, requests, finish: () => { finish = true; } };
}

async function signIn(page) {
  await page.goto(`${h.url}#account`);
  await page.click("#cee-account-login");
  const popup = page.waitForEvent("popup");
  await page.click("#cee-account-continue");
  const browser = await popup;
  await browser.close();
  await page.locator("#cee-account-name").waitFor();
}

test("account is disabled by default and makes no login requests", async () => {
  const page = await h.page();
  const requests = [];
  page.on("request", request => { if (request.url().startsWith(base)) requests.push(request.url()); });
  await page.goto(`${h.url}#account`);
  await page.locator("#cee-account-login").waitFor();
  assert.equal(await page.locator("#cee-account-login").isDisabled(), true);
  assert.deepEqual(requests, []);
  assert.deepEqual(page.errors, []);
});

for (const [admin, moderator, label] of [[true, false, "Administrator"], [false, true, "Moderator"], [false, false, "Community-Mitglied"]]) {
  test(`Discord account shows server-verified ${label} and signs out`, async () => {
    const { page, requests } = await configuredPage({ admin, moderator });
    await signIn(page);
    assert.match(await page.locator("#cee-account-name").textContent(), /PRIVATE-CREATOR/);
    assert.match(await page.locator("#cee-account-role").textContent(), new RegExp(label));
    if (!admin) assert.doesNotMatch(await page.locator("#cee-account-role").textContent(), /Administrator/);
    assert.equal(await page.evaluate(() => JSON.stringify(localStorage).includes("PRIVATE-CREATOR")), false);
    assert.equal(await page.evaluate(token => JSON.stringify(localStorage).includes(token), token), false);
    assert.equal(await page.evaluate(() => localStorage.getItem("cee.analytics.consent")), null);
    await page.click("#cee-account-logout");
    await page.locator("#cee-account-login").waitFor();
    assert.equal(requests.find(r => r.path === "/logout").authorization, `Bearer ${token}`);
    assert.equal(requests.filter(r => r.path === "/auth/poll").length, 1);
    assert.deepEqual(page.errors, []);
  });
}

test("account deletion requires confirmation and leaves local plugins untouched", async () => {
  const { page, requests } = await configuredPage();
  await signIn(page);
  await page.evaluate(() => localStorage.setItem("cee.account-test-file", "local-plugin"));
  await page.click("#cee-account-delete");
  const dialog = page.locator("dialog[open]");
  await dialog.getByRole("button", { name: "Abbrechen", exact: true }).click();
  assert.equal(requests.some(r => r.path === "/account"), false);
  await page.click("#cee-account-delete");
  await dialog.getByRole("button", { name: "Konto löschen", exact: true }).click();
  await page.locator("#cee-account-login").waitFor();
  assert.equal(requests.find(r => r.path === "/account").method, "DELETE");
  assert.equal(await page.evaluate(() => localStorage.getItem("cee.account-test-file")), "local-plugin");
  assert.deepEqual(page.errors, []);
});

test("cancelling a pending browser login cannot silently sign in later", async () => {
  const { page, requests, finish } = await configuredPage({ pending: true });
  await page.goto(`${h.url}#account`);
  await page.click("#cee-account-login");
  const firstPoll = page.waitForRequest(request => request.url() === `${base}/auth/poll`);
  const popup = page.waitForEvent("popup");
  await page.click("#cee-account-continue");
  await firstPoll;
  await (await popup).close();
  await page.click("#cee-account-cancel");
  finish();
  await page.locator("#cee-account-login").waitFor();
  assert.equal(await page.locator("#cee-account-name").count(), 0);
  assert.equal(requests.filter(r => r.path === "/auth/poll").length, 1);
  assert.deepEqual(page.errors, []);
});


for (const width of [1280, 860, 390]) test(`account opens from the rightmost header icon at ${width}px without a sidebar entry`, async () => {
  const page = await h.page();
  await page.setViewportSize({ width, height: 900 });
  await page.goto(`${h.url}#start`);
  const button = page.locator("#cee-account-button");
  assert.equal(await button.count(), 1);
  assert.equal(await button.getAttribute("aria-label"), "Konto");
  assert.equal((await button.textContent()).trim(), "");
  assert.equal(await button.locator("svg").count(), 1);
  assert.equal(await page.locator('#cee-areas [data-tab="account"]:visible').count(), 0);
  const rightmost = () => page.evaluate(() => {
    const b = document.getElementById("cee-account-button"), r = b.getBoundingClientRect();
    const bar = document.querySelector(".cee-navbar"), bounds = bar.getBoundingClientRect();
    return r.left >= 0 && r.right <= innerWidth && r.top >= bounds.top && r.bottom <= bounds.bottom
      && Math.abs(bounds.right - parseFloat(getComputedStyle(bar).paddingRight) - r.right) <= 1
      && b.parentElement.lastElementChild === b && document.documentElement.scrollWidth <= innerWidth;
  });
  assert.equal(await rightmost(), true);
  await button.focus();
  await page.keyboard.press("Enter");
  await page.locator("#cee-area-account").waitFor({ state: "visible" });
  assert.equal(await button.getAttribute("aria-current"), "page");
  assert.equal(await page.locator("#cee-area-account").getAttribute("aria-labelledby"), "cee-account-button");
  assert.equal(await page.locator("#cee-account-login").isDisabled(), true);
  await page.goto(`${h.url}#emu`);
  await page.locator("#cee-area-emu").waitFor({ state: "visible" });
  assert.equal(await button.getAttribute("aria-current"), "false");
  assert.equal(await rightmost(), true);
  assert.deepEqual(page.errors, []);
});
