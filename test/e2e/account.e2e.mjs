import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { setUp } from "./harness.mjs";

let h;
before(async () => { h = await setUp(); });
after(async () => { await h.tearDown(); });
const website = "https://gelumpe.morgenschiss.de";
const base = "https://morgenschiss.de/api/blechtribe";
const cookieName = "__Host-blechtribe_session";
const cookieValue = "c".repeat(64);
const profileId = "a".repeat(32);

async function configuredPage({ admin = false, moderator = false, pending = false, persisted = false, blockedPersistence = false } = {}) {
  const page = await h.page();
  const context = page.context(), requests = [], observations = [];
  let finish = !pending, activeSession = persisted, grant = null, serial = 0, savedProfile = null, failNextProfileSave = false;
  const profile = { expires_at: new Date(Date.now() + 30 * 24 * 3600000).toISOString(), user: { id: "1563936335411019856", display_name: "PRIVATE-CREATOR", avatar_url: "" }, permissions: { admin, moderator } };
  function observe(target) {
    if (!target.errors) {
      target.errors = [];
      target.on("pageerror", error => target.errors.push(error.message));
      target.on("console", message => { if (message.type() === "error") target.errors.push(message.text()); });
    }
    const expected = [];
    target.on("console", message => {
      if (message.type() !== "error") return;
      const path = message.location().url;
      if (path === `${base}/session` && /status of 401\b/.test(message.text())
        || path === `${base}/profile` && /status of 503\b/.test(message.text())
        || path === `${base}/profiles/${profileId}` && /status of 404\b/.test(message.text())) expected.push(message.text());
    });
    observations.push({ page: target, expected });
    return target;
  }
  observe(page);
  await context.route(`${website}/**`, async route => {
    const url = new URL(route.request().url());
    if (url.pathname === "/app/account-config.mjs") return route.fulfill({ contentType: "text/javascript", body: `export const ACCOUNT_CONFIG = ${JSON.stringify({ enabled: true, apiBase: base })};` });
    const local = new URL(url.pathname + url.search, h.url);
    const response = await route.fetch({ url: local.href });
    await route.fulfill({ response });
  });
  await context.route(`${base}/**`, async route => {
    const request = route.request(), url = new URL(request.url()), path = url.pathname.slice("/api/blechtribe".length);
    const requestHeaders = await request.allHeaders();
    const hasSessionCookie = (requestHeaders.cookie ?? "").split(/;\s*/).includes(`${cookieName}=${cookieValue}`);
    requests.push({ path, method: request.method(), body: request.postData(), authorization: requestHeaders.authorization, hasSessionCookie, origin: requestHeaders.origin });
    const headers = { "access-control-allow-origin": website, "access-control-allow-credentials": "true", vary: "Origin" };
    const cookie = (value, age) => `${cookieName}=${value}; Path=/; Max-Age=${age}; Secure; HttpOnly; SameSite=Lax`;
    if (request.method() === "OPTIONS") return route.fulfill({ headers: { ...headers, "access-control-allow-methods": "GET, POST, DELETE", "access-control-allow-headers": "content-type" }, status: 204 });
    if (path === "/login") {
      assert.equal(url.searchParams.get("ticket"), grant?.request_id);
      return route.fulfill({ headers, contentType: "text/html", body: "<!doctype html><title>Discord test login</title>" });
    }
    assert.equal(requestHeaders.origin, website);
    assert.equal(requestHeaders.authorization, undefined, "browser account requests never carry a bearer token");
    if (path === "/auth/start") {
      assert.deepEqual(request.postDataJSON(), { mode: "cookie" });
      grant = { request_id: (++serial).toString(16).padStart(64, "0"), poll_secret: "b".repeat(64), claimed: false };
      return route.fulfill({ headers, json: { request_id: grant.request_id, poll_secret: grant.poll_secret, login_url: `${base}/login?ticket=${grant.request_id}`, expires_in: 300, interval: 1 } });
    }
    if (path === "/auth/poll") {
      assert.deepEqual(request.postDataJSON(), { request_id: grant?.request_id, poll_secret: grant?.poll_secret });
      if (!finish) return route.fulfill({ headers, status: 202, json: { status: "pending" } });
      assert.equal(grant.claimed, false, "a completed login grant is claimed once");
      grant.claimed = true;
      activeSession = true;
      return route.fulfill({ headers: blockedPersistence ? headers : { ...headers, "set-cookie": cookie(cookieValue, 30 * 24 * 3600) }, json: profile });
    }
    if (path === "/auth/cancel") {
      assert.deepEqual(request.postDataJSON(), { request_id: grant?.request_id, poll_secret: grant?.poll_secret });
      if (grant?.claimed) activeSession = false;
      grant = null;
      return route.fulfill({ headers, status: 204 });
    }
    if (path === "/session") {
      if (activeSession && hasSessionCookie) return route.fulfill({ headers, json: profile });
      return route.fulfill({ headers: { ...headers, "set-cookie": cookie("", 0) }, status: 401, json: { error: "unauthorized" } });
    }
    if (path === "/profile") {
      assert.ok(activeSession && hasSessionCookie);
      const identity = { display_name: profile.user.display_name, avatar_url: profile.user.avatar_url };
      if (request.method() === "GET") return route.fulfill({ headers, json: savedProfile ?? { ...identity, profile_id: null, visibility: "private", bio: "", links: [] } });
      assert.equal(request.method(), "POST");
      const draft = request.postDataJSON();
      assert.deepEqual(Object.keys(draft).sort(), ["bio", "links", "visibility"]);
      assert.ok(draft.links.length <= 3);
      if (failNextProfileSave) {
        failNextProfileSave = false;
        return route.fulfill({ headers, status: 503, json: { error: "unavailable" } });
      }
      savedProfile = { ...identity, ...draft, profile_id: profileId };
      return route.fulfill({ headers, json: savedProfile });
    }
    if (path === `/profiles/${profileId}`) {
      assert.equal(request.method(), "GET");
      assert.equal(hasSessionCookie, false, "visitor requests omit cookies even for an authenticated owner");
      if (!savedProfile) return route.fulfill({ headers, status: 404, json: { error: "not_found" } });
      const { display_name, visibility, bio, links } = savedProfile;
      const visitor = { display_name, visibility };
      return route.fulfill({ headers, json: visibility === "private" ? visitor : { ...visitor, profile_id: profileId, bio, links } });
    }
    if (["/logout", "/account"].includes(path)) {
      if (path === "/account") savedProfile = null;
      assert.equal(hasSessionCookie, true, "mutations use the real browser cookie");
      activeSession = false;
      return route.fulfill({ headers: { ...headers, "set-cookie": cookie("", 0) }, status: 204 });
    }
    throw new Error(`unexpected account route ${path}`);
  });
  if (persisted) await context.addCookies([{ name: cookieName, value: cookieValue, url: "https://morgenschiss.de", httpOnly: true, secure: true, sameSite: "Lax", expires: Math.floor(Date.now() / 1000) + 30 * 24 * 3600 }]);
  return { page, context, requests, failProfileSave: () => { failNextProfileSave = true; }, finish: () => { finish = true; }, revoke: () => { activeSession = false; }, openPage: async () => observe(await context.newPage()), assertErrors: () => { for (const item of observations) assert.deepEqual(item.page.errors, item.expected); } };
}

async function signIn(page) {
  await page.goto(`${website}/#account`);
  await page.click("#cee-account-login");
  const popup = page.waitForEvent("popup");
  await page.click("#cee-account-continue");
  await (await popup).close();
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
  test(`Discord cookie account restores server-verified ${label} after reload and signs out`, async () => {
    const f = await configuredPage({ admin, moderator }), { page, requests } = f;
    await signIn(page);
    assert.match(await page.locator("#cee-account-name").textContent(), /PRIVATE-CREATOR/);
    assert.match(await page.locator("#cee-account-role").textContent(), new RegExp(label));
    if (!admin) assert.doesNotMatch(await page.locator("#cee-account-role").textContent(), /Administrator/);
    const stored = await page.evaluate(() => JSON.stringify({ local: localStorage, session: sessionStorage, cookie: document.cookie }));
    assert.doesNotMatch(stored, /PRIVATE-CREATOR/);
    assert.equal(stored.includes(cookieValue), false);
    assert.equal(await page.evaluate(() => localStorage.getItem("cee.analytics.consent")), null);
    const cookie = (await page.context().cookies(base)).find(item => item.name === cookieName);
    assert.ok(cookie);
    assert.equal(cookie.httpOnly, true);
    assert.equal(cookie.secure, true);
    assert.equal(cookie.sameSite, "Lax");
    assert.equal(cookie.domain, "morgenschiss.de");
    assert.equal(cookie.path, "/");
    assert.ok(cookie.expires > Date.now() / 1000 + 29 * 24 * 3600);
    const before = requests.length;
    await page.reload();
    await page.locator("#cee-account-name").waitFor();
    assert.match(await page.locator("#cee-account-role").textContent(), new RegExp(label));
    assert.equal(requests.slice(before).some(request => request.path === "/auth/start"), false);
    assert.ok(requests.slice(before).some(request => request.path === "/session" && request.hasSessionCookie));
    await page.click("#cee-account-logout");
    await page.locator("#cee-account-login").waitFor();
    assert.equal(requests.find(request => request.path === "/logout").hasSessionCookie, true);
    assert.equal(requests.filter(request => request.path === "/auth/poll").length, 1);
    assert.equal((await page.context().cookies(base)).some(item => item.name === cookieName), false);
    await page.reload();
    await page.locator("#cee-account-login:not([disabled])").waitFor();
    assert.equal(await page.locator("#cee-account-name").count(), 0);
    f.assertErrors();
  });
}

test("blocked cookie persistence never reports a successful sign-in", async () => {
  const f = await configuredPage({ blockedPersistence: true }), { page, requests } = f;
  await page.goto(`${website}/#account`);
  await page.click("#cee-account-login");
  const popup = page.waitForEvent("popup");
  await page.click("#cee-account-continue");
  await (await popup).close();
  await page.locator("#cee-account-login:not([disabled])").waitFor();
  await page.locator("#app-toasts .cee-toast", { hasText: "Dein Browser konnte die Sitzung nicht speichern" }).waitFor();
  assert.equal(await page.locator("#cee-account-name").count(), 0);
  assert.equal(await page.locator("#cee-account-role").count(), 0);
  assert.equal(requests.filter(request => request.path === "/auth/poll").length, 1);
  assert.ok(requests.some(request => request.path === "/auth/cancel"));
  assert.equal((await page.context().cookies(base)).some(item => item.name === cookieName), false);
  f.assertErrors();
});

test("an existing cookie restores on startup and reopening a tab without trusting cached profile data", async () => {
  const f = await configuredPage({ persisted: true }), { page, requests } = f;
  const startupSession = page.waitForRequest(request => request.url() === `${base}/session`);
  await page.goto(`${website}/#start`);
  await startupSession;
  await page.click("#cee-sd-menu-button");
  const name = page.locator("#cee-menu-account-name");
  await name.filter({ hasText: "PRIVATE-CREATOR" }).waitFor();
  assert.equal(new URL(page.url()).hash, "#start");
  await page.click("#cee-menu-account");
  await page.locator("#cee-account-name").waitFor();
  assert.equal(requests.some(request => request.path === "/auth/start"), false);
  assert.ok(requests.some(request => request.path === "/session" && request.hasSessionCookie));
  await page.close();
  const reopened = await f.openPage();
  await reopened.goto(`${website}/#account`);
  await reopened.locator("#cee-account-name").waitFor();
  assert.match(await reopened.locator("#cee-account-name").textContent(), /PRIVATE-CREATOR/);
  f.assertErrors();
});

test("profile saves and previews three links and serves the saved visibility to visitors", async () => {
  const f = await configuredPage({ persisted: true }), { page } = f;
  await page.setViewportSize({ width: 1280, height: 900 });
  const open = async () => {
    await page.click("#cee-sd-menu-button");
    await page.click("#cee-menu-account");
  await page.click("#cee-account-profile");
  };
  await page.goto(`${website}/#start`);
  await open();
  const dialog = page.locator("#cee-profile-dialog");
  const bio = dialog.getByLabel("Kurzbeschreibung");
  const add = dialog.getByRole("button", { name: "Link hinzufügen" });
  await bio.fill("Electribe und Live-Sets");
  for (const [index, title] of ["Musik", "Plugins", "Live-Sets"].entries()) {
    await add.click();
    await dialog.getByLabel("Linktitel").nth(index).fill(title);
    await dialog.getByLabel("Linkadresse").nth(index).fill(`https://example.com/${index}`);
  }
  assert.equal(await add.isDisabled(), true);
  assert.equal(await dialog.locator("form").evaluate(form => (
    Boolean(form.querySelector("textarea").compareDocumentPosition(form.querySelector("ul")) & Node.DOCUMENT_POSITION_FOLLOWING)
  )), true);
  const previewTab = dialog.getByRole("tab", { name: "Vorschau" });
  const preview = dialog.locator("#cee-profile-preview");
  await previewTab.click();
  assert.equal(await preview.locator(".cee-profile-name").textContent(), "PRIVATE-CREATOR");
  assert.equal(await preview.locator(".cee-profile-bio").textContent(), "Electribe und Live-Sets");
  const links = preview.getByRole("link");
  assert.deepEqual(await links.allTextContents(), ["Musik", "Plugins", "Live-Sets"]);
  const positions = await links.evaluateAll(nodes => nodes.map(node => {
    const { x, y } = node.closest("li").getBoundingClientRect();
    return { x, y };
  }));
  assert.equal(new Set(positions.map(({ y }) => y)).size, 1);
  assert.ok(positions[0].x < positions[1].x && positions[1].x < positions[2].x);
  assert.equal(await preview.evaluate(panel => (
    Boolean(panel.querySelector("p").compareDocumentPosition(panel.querySelector("ul")) & Node.DOCUMENT_POSITION_FOLLOWING)
  )), true);
  await page.setViewportSize({ width: 390, height: 844 });
  assert.equal(await dialog.evaluate(node => node.scrollWidth <= node.clientWidth), true);
  assert.equal(await links.evaluateAll(nodes => new Set(nodes.map(node => node.closest("li").getBoundingClientRect().y)).size), 3);
  const editTab = dialog.getByRole("tab", { name: "Bearbeiten" });
  const visibility = dialog.getByLabel("Sichtbarkeit");
  const save = dialog.getByRole("button", { name: "Speichern", exact: true });
  const visitorTab = dialog.getByRole("tab", { name: "Besucheransicht" });
  const visitor = dialog.locator("#cee-profile-visitor");
  async function saveProfile() {
    const saved = page.waitForResponse(response => response.url() === `${base}/profile` && response.request().method() === "POST");
    await save.click();
    assert.equal((await saved).status(), 200);
  }
  await visitorTab.click();
  await visitor.getByText("Speichere dein Profil, um die Besucheransicht zu öffnen.").waitFor();
  await editTab.click();
  assert.equal(await visibility.inputValue(), "private");
  await saveProfile();
  await page.reload();
  await open();
  assert.equal(await bio.inputValue(), "Electribe und Live-Sets");
  await previewTab.click();
  assert.deepEqual(await links.allTextContents(), ["Musik", "Plugins", "Live-Sets"]);
  await visitorTab.click();
  await visitor.getByText("Dieses Profil ist privat.").waitFor();
  assert.equal(await visitor.locator(".cee-profile-name").textContent(), "PRIVATE-CREATOR");
  assert.equal(await visitor.locator(".cee-profile-bio, .cee-profile-link-grid").count(), 0);

  const shareUrl = await visitor.getByRole("link", { name: "Besucherlink öffnen" }).getAttribute("href");
  assert.equal(shareUrl, `${website}/profile.html#${profileId}`);
  const guest = await f.openPage();
  await guest.goto(shareUrl);
  const guestView = guest.locator("#cee-visitor-profile");
  await guestView.getByText("Dieses Profil ist privat.").waitFor();
  assert.equal(await guestView.locator(".cee-profile-name").textContent(), "PRIVATE-CREATOR");
  assert.equal(await guestView.getByRole("link").count(), 0);
  await guest.getByRole("link", { name: "Datenschutzerklärung lesen" }).click();
  await guest.getByRole("heading", { name: "Datenschutzerklärung für GELUMPE" }).waitFor();
  await guest.getByRole("link", { name: "English", exact: true }).click();
  await guest.getByRole("heading", { name: "GELUMPE privacy notice" }).waitFor();
  await guest.goto(shareUrl);
  await guestView.getByText("Dieses Profil ist privat.").waitFor();


  await editTab.click();
  await visibility.selectOption("public");
  await bio.fill("Öffentliche Beschreibung");
  await previewTab.click();
  assert.equal(await preview.locator(".cee-profile-bio").textContent(), "Öffentliche Beschreibung");
  await visitorTab.click();
  await visitor.getByText("Dieses Profil ist privat.").waitFor();
  await editTab.click();
  await saveProfile();
  await visitorTab.click();
  await visitor.getByText("Öffentliche Beschreibung").waitFor();
  assert.deepEqual(await visitor.locator(".cee-profile-link-grid a").allTextContents(), ["Musik", "Plugins", "Live-Sets"]);
  await guest.reload();
  await guestView.getByText("Öffentliche Beschreibung").waitFor();
  assert.deepEqual(await guestView.getByRole("link").allTextContents(), ["Musik", "Plugins", "Live-Sets"]);

  await editTab.click();
  await visibility.selectOption("private");
  await saveProfile();
  await guest.reload();
  await guestView.getByText("Dieses Profil ist privat.").waitFor();
  assert.equal(await guestView.locator(".cee-profile-bio, .cee-profile-link-grid").count(), 0);

  await dialog.getByRole("button", { name: "Schließen", exact: true }).click();
  await page.click("#cee-sd-menu-button");
  await page.click("#cee-menu-account");
  await page.click("#cee-account-delete");
  await page.locator("dialog[open]").getByRole("button", { name: "Konto löschen", exact: true }).click();
  await page.locator("#cee-account-login").waitFor();
  await guest.reload();
  await guestView.getByText("Profil nicht gefunden.").waitFor();
  f.assertErrors();
});

test("profile preserves a local draft through a failed save and imports it privately on retry", async () => {
  const f = await configuredPage({ persisted: true }), { page, requests } = f;
  const key = "cee.profile.draft.1563936335411019856";
  const draft = { bio: "Lokal begonnen", links: [{ title: "Musik", url: "https://example.com/music" }] };
  await page.goto(`${website}/#start`);
  await page.evaluate(([key, draft]) => localStorage.setItem(key, JSON.stringify(draft)), [key, draft]);
  await page.click("#cee-sd-menu-button");
  await page.click("#cee-menu-account");
  await page.click("#cee-account-profile");
  const dialog = page.locator("#cee-profile-dialog");
  assert.equal(await dialog.getByLabel("Kurzbeschreibung").inputValue(), draft.bio);
  assert.equal(await dialog.getByLabel("Sichtbarkeit").inputValue(), "private");
  assert.equal(requests.filter(request => request.path === "/profile" && request.method === "POST").length, 0);
  const button = dialog.getByRole("button", { name: "Speichern", exact: true });
  f.failProfileSave();
  await button.click();
  await page.getByText("Der Profilentwurf konnte nicht gespeichert werden.").waitFor();
  assert.equal(await dialog.getByLabel("Kurzbeschreibung").inputValue(), draft.bio);
  assert.equal(await page.evaluate(key => localStorage.getItem(key), key), JSON.stringify(draft));
  await button.click();
  await page.getByText("Profilentwurf gespeichert.").waitFor();
  assert.equal(await page.evaluate(key => localStorage.getItem(key), key), null);
  const [first, second] = requests.filter(request => request.path === "/profile" && request.method === "POST");
  assert.deepEqual(JSON.parse(first.body), { visibility: "private", ...draft });
  assert.equal(first.body, second.body);
  f.assertErrors();
});

test("signed in, the settings menu shows the name and leads to the account, whose page has the settings and the sign-out", async () => {
  const f = await configuredPage({ persisted: true }), { page, requests } = f;
  await page.goto(`${website}/#start`);
  await page.click("#cee-sd-menu-button");
  await page.locator("#cee-menu-account-name").filter({ hasText: "PRIVATE-CREATOR" }).waitFor();
  assert.deepEqual((await page.locator("#cee-sd-menu button:visible").allTextContents()).map(text => text.trim()), ["PRIVATE-CREATOR", "Erweiterte Einstellungen"]);
  await page.click("#cee-menu-account");
  assert.equal(await page.locator("#cee-sd-menu").isVisible(), false);
  await page.click("#cee-account-settings");
  assert.equal(new URL(page.url()).hash, "#settings");
  await page.click("#cee-sd-menu-button");
  await page.click("#cee-menu-account");
  await page.click("#cee-account-logout");
  await page.locator("#cee-account-login:not([disabled])").waitFor();
  assert.equal(await page.locator("#cee-menu-account-name").textContent(), "Nicht angemeldet");
  assert.ok(requests.some(({ path }) => path === "/logout"));
  f.assertErrors();
});

test("a revoked cookie is cleared by startup 401 and never restores cached administrator rights", async () => {
  const f = await configuredPage({ persisted: true, admin: true }), { page, requests } = f;
  f.revoke();
  await page.goto(`${website}/#account`);
  await page.locator("#cee-account-login:not([disabled])").waitFor();
  assert.equal(await page.locator("#cee-account-name").count(), 0);
  assert.equal(await page.locator("#cee-account-role").count(), 0);
  assert.equal(requests.some(request => request.path === "/auth/start"), false);
  assert.equal((await page.context().cookies(base)).some(item => item.name === cookieName), false);
  f.assertErrors();
});

test("account deletion requires confirmation, clears persistence and leaves local plugins untouched", async () => {
  const f = await configuredPage(), { page, requests } = f;
  await signIn(page);
  await page.evaluate(() => localStorage.setItem("cee.account-test-file", "local-plugin"));
  await page.click("#cee-account-delete");
  const dialog = page.locator("dialog[open]");
  await dialog.getByRole("button", { name: "Abbrechen", exact: true }).click();
  assert.equal(requests.some(request => request.path === "/account"), false);
  await page.click("#cee-account-delete");
  await dialog.getByRole("button", { name: "Konto löschen", exact: true }).click();
  await page.locator("#cee-account-login").waitFor();
  assert.equal(requests.find(request => request.path === "/account").method, "DELETE");
  assert.equal(requests.find(request => request.path === "/account").hasSessionCookie, true);
  assert.equal(await page.evaluate(() => localStorage.getItem("cee.account-test-file")), "local-plugin");
  await page.reload();
  await page.locator("#cee-account-login:not([disabled])").waitFor();
  assert.equal(await page.locator("#cee-account-name").count(), 0);
  assert.equal((await page.context().cookies(base)).some(item => item.name === cookieName), false);
  f.assertErrors();
});

test("cancelling a pending browser login revokes its grant and cannot silently sign in later", async () => {
  const f = await configuredPage({ pending: true }), { page, requests } = f;
  await page.goto(`${website}/#account`);
  await page.click("#cee-account-login");
  const firstPoll = page.waitForRequest(request => request.url() === `${base}/auth/poll`);
  const popup = page.waitForEvent("popup");
  await page.click("#cee-account-continue");
  await firstPoll;
  await (await popup).close();
  const cancelled = page.waitForRequest(request => request.url() === `${base}/auth/cancel`);
  await page.click("#cee-account-cancel");
  await cancelled;
  f.finish();
  await page.locator("#cee-account-login:not([disabled])").waitFor();
  assert.equal(await page.locator("#cee-account-name").count(), 0);
  assert.equal(requests.filter(request => request.path === "/auth/poll").length, 1);
  await page.reload();
  await page.locator("#cee-account-login:not([disabled])").waitFor();
  assert.equal(await page.locator("#cee-account-name").count(), 0);
  f.assertErrors();
});

for (const width of [1280, 860, 390]) test(`account opens from the settings menu, the rightmost header icon, at ${width}px without a sidebar entry`, async () => {
  const page = await h.page();
  await page.setViewportSize({ width, height: 900 });
  await page.goto(`${h.url}#start`);
  const button = page.locator("#cee-sd-menu-button");
  assert.equal(await button.count(), 1);
  assert.equal(await button.getAttribute("aria-label"), "Einstellungen");
  assert.equal((await button.textContent()).trim(), "");
  assert.equal(await button.locator("svg").count(), 1);
  assert.equal(await page.locator('#cee-areas [data-tab="account"]:visible').count(), 0);
  const rightmost = () => page.evaluate(() => {
    const b = document.getElementById("cee-sd-menu-button"), r = b.getBoundingClientRect();
    const bar = document.querySelector(".cee-navbar"), bounds = bar.getBoundingClientRect();
    return r.left >= 0 && r.right <= innerWidth && r.top >= bounds.top && r.bottom <= bounds.bottom
      && Math.abs(bounds.right - parseFloat(getComputedStyle(bar).paddingRight) - r.right) <= 1
      && b.parentElement.parentElement.lastElementChild === b.parentElement && document.documentElement.scrollWidth <= innerWidth;
  });
  assert.equal(await rightmost(), true);
  await button.focus();
  await page.keyboard.press("Enter");
  const menu = page.locator("#cee-sd-menu");
  const manage = page.locator("#cee-menu-account");
  await menu.waitFor();
  assert.equal(await page.locator("#cee-area-account").isVisible(), false);
  assert.equal(await button.getAttribute("aria-expanded"), "true");
  await page.keyboard.press("Escape");
  assert.equal(await menu.isVisible(), false);
  assert.equal(await button.evaluate(el => el === document.activeElement), true);
  await button.click();
  await page.mouse.click(1, 1);
  assert.equal(await menu.isVisible(), false);
  await button.click();
  assert.equal(await page.locator("#cee-menu-account-name").textContent(), "Nicht angemeldet");
  await manage.click();
  await page.locator("#cee-area-account").waitFor({ state: "visible" });
  assert.equal(await manage.getAttribute("aria-current"), "page");
  assert.equal(await page.locator("#cee-area-account").getAttribute("aria-labelledby"), "cee-tab-account");
  assert.equal(await page.locator("#cee-account-login").isDisabled(), true);
  await page.goto(`${h.url}#emu`);
  await page.locator("#cee-area-emu").waitFor({ state: "visible" });
  assert.equal(await manage.getAttribute("aria-current"), "false");
  assert.equal(await rightmost(), true);
  assert.deepEqual(page.errors, []);
});

test("consented account analytics distinguish login from restore and omit Discord data", async () => {
  const { page } = await configuredPage();
  const events = [];
  await page.route("**/app/analytics-config.mjs", route => route.fulfill({
    contentType: "text/javascript",
    body: 'export const ANALYTICS_CONFIG = { enabled: true, projectKey: "phc_test", privacyUrl: "./analytics-privacy.html", policyVersion: "account-analytics-test", geoipReady: true };',
  }));
  await page.route("https://eu.i.posthog.com/**", route => {
    if (route.request().method() === "POST") events.push(route.request().postDataJSON());
    return route.fulfill({ json: { status: 1 }, headers: { "access-control-allow-origin": website } });
  });
  const emitted = (event, state) => page.waitForRequest(request => {
    if (!request.url().startsWith("https://eu.i.posthog.com/") || request.method() !== "POST") return false;
    const body = request.postDataJSON();
    return body.event === event && body.properties.account_state === state;
  });
  await page.goto(`${website}/#account`);
  await page.locator("#cee-account-login:not([disabled])").waitFor();
  assert.deepEqual(events, []);
  const guest = emitted("page_viewed", "signed_out");
  await page.click("#cee-analytics-choice-accept-all");
  await guest;
  await page.click("#cee-account-login");
  const signIn = emitted("account_sign_in");
  const signedIn = emitted("account_state_observed", "signed_in");
  const popup = page.waitForEvent("popup");
  await page.click("#cee-account-continue");
  await (await popup).close();
  await Promise.all([signIn, signedIn]);
  const restored = page.waitForRequest(request => {
    if (!request.url().startsWith("https://eu.i.posthog.com/") || request.method() !== "POST") return false;
    const { event, properties } = request.postDataJSON();
    return (event === "page_viewed" || event === "account_state_observed") && properties.account_state === "signed_in";
  });
  await page.reload();
  await restored;
  const signedOut = emitted("account_state_observed", "signed_out");
  await page.click("#cee-account-logout");
  await signedOut;
  await page.waitForTimeout(100);
  assert.equal(events.filter(e => e.event === "account_sign_in").length, 1);
  assert.doesNotMatch(JSON.stringify(events), /PRIVATE-CREATOR|1563936335411019856/);
  assert.equal(JSON.stringify(events).includes(cookieValue), false);
});
