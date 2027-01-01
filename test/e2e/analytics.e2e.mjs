import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { setUp, go } from "./harness.mjs";
import { drumTrack, RATE } from "../loop-audio.mjs";
import { toWav16 } from "../../src/loop-cut.mjs";
import { analyticsBuildConfig } from "../../tools/analytics-config.mjs";

let h;
before(async () => { h = await setUp(); });
after(async () => { await h.tearDown(); });

test("failed persistence warns honestly and withdrawal still stops the current session", async () => {
  const { page, requests } = await configuredPage();
  await page.goto(h.url);
  await page.locator("#cee-analytics-consent").waitFor();
  await page.click("#cee-analytics-choice-settings");
  await page.locator("#cee-analytics-consent label").filter({ has: page.locator("#cee-analytics-choice-app") }).click();
  await page.click("#cee-analytics-choice-save");
  await page.locator("#cee-analytics-consent").waitFor({ state: "detached" });
  await go(page, "settings");
  await page.evaluate(() => {
    const set = Storage.prototype.setItem, remove = Storage.prototype.removeItem;
    Storage.prototype.setItem = function (key, value) { if (key.startsWith("cee.analytics")) throw new DOMException("blocked", "SecurityError"); return set.call(this, key, value); };
    Storage.prototype.removeItem = function (key) { if (key.startsWith("cee.analytics")) throw new DOMException("blocked", "SecurityError"); return remove.call(this, key); };
  });
  await page.click("#cee-analytics-settings-reject");
  await page.locator("#app-toasts .cee-toast", { hasText: "konnte aber nicht gespeichert" }).waitFor();
  assert.equal(await page.locator("#cee-analytics-settings-app").isChecked(), false);
  const before = requests.length;
  await page.click("#cee-tab-scripts");
  assert.equal(requests.length, before);
  assert.deepEqual(page.errors, []);
});

async function configuredPage({ bundled = false } = {}) {
  const page = await h.page();
  const requests = [];
  const config = bundled ? analyticsBuildConfig({
    GELUMPE_ANALYTICS_BETA_ENABLED: "true", GELUMPE_ANALYTICS_PROJECT_KEY: "phc_test",
    GELUMPE_ANALYTICS_POLICY_VERSION: "analytics-test-v1", GELUMPE_ANALYTICS_GEOIP_READY: "true",
  }, "1.5.0-beta.12") : { enabled: true, projectKey: "phc_abcdefghijklmnopqrstuvwxyz0123456789ABCDEFGHIJKLMN", privacyUrl: "https://example.invalid/privacy", policyVersion: "analytics-test-v1", geoipReady: true, appVersion: "test" };
  await page.route("**/app/analytics-config.mjs", route => route.fulfill({
    status: 200,
    contentType: "text/javascript",
    body: `export const ANALYTICS_CONFIG = ${JSON.stringify(config)};`,
  }));
  await page.route("https://eu.i.posthog.com/**", async route => {
    if (route.request().method() === "POST") requests.push(route.request().postDataJSON());
    await route.fulfill({ status: 200, contentType: "application/json", headers: { "access-control-allow-origin": "*" }, body: "{\"status\":1}" });
  });
  return { page, requests };
}

test("unconfigured analytics offers no consent prompt or enabled sharing control", async () => {
  const page = await h.page();
  const requests = [];
  page.on("request", request => { if (/posthog\.com/.test(request.url())) requests.push(request.url()); });
  await page.goto(`${h.url}#settings`);
  await page.locator("#cee-set-language").waitFor();
  assert.equal(await page.locator("#cee-analytics-settings").count(), 1);
  assert.equal(await page.locator("#cee-analytics-settings-app").isDisabled(), true);
  assert.equal(await page.locator("#cee-analytics-settings-accept-all").isDisabled(), true);
  assert.equal(await page.locator("#cee-analytics-settings-app").isChecked(), false);
  assert.equal(await page.locator("#cee-analytics-consent").count(), 0);
  assert.equal(await page.locator("#cee-analytics-settings-device").isDisabled(), true);
  assert.equal(await page.locator("#cee-analytics-settings-device").isChecked(), false);
  await page.locator("#cee-analytics-settings").getByRole("button", { name: "Datenschutzerklärung lesen" }).click();
  const notice = page.locator('dialog[aria-labelledby="cee-analytics-privacy-title"]');
  await notice.frameLocator("iframe").getByRole("heading", { name: "Datenschutzerklärung für GELUMPE" }).waitFor();
  await notice.frameLocator("iframe").getByRole("heading", { name: "Discord-Konto und Profile" }).waitFor();
  await notice.getByRole("button", { name: "Schließen" }).click();
  assert.deepEqual(requests, []);
  assert.deepEqual(page.errors, []);
});

test("privacy links keep arbitrary HTTPS destinations on the app's external new-window path", async () => {
  const { page, requests } = await configuredPage();
  await page.goto(h.url);
  await page.locator("#cee-analytics-consent").waitFor();
  assert.equal(await page.locator("#cee-analytics-consent a").getAttribute("target"), "_blank");
  const nativeLink = await page.evaluate(async () => {
    const app = window.__GELUMPE_APP;
    window.__GELUMPE_APP = { version: "test" };
    try {
      const { createAnalyticsSettings } = await import("/app/analytics-settings.mjs");
      const link = createAnalyticsSettings().querySelector("a");
      return { href: link.href, target: link.target, rel: link.rel };
    } finally { window.__GELUMPE_APP = app; }
  });
  assert.deepEqual(nativeLink, { href: "https://example.invalid/privacy", target: "_blank", rel: "noopener noreferrer" });
  assert.deepEqual(requests, [], "checking the link does not grant consent or contact analytics");
  assert.deepEqual(page.errors, []);
});

test("sharing starts only after an explicit choice and can be withdrawn in settings", async () => {
  const { page, requests } = await configuredPage();
  await page.goto(h.url);
  await page.locator("#cee-analytics-consent").waitFor();
  assert.equal(await page.locator("#cee-analytics-choice-app").count(), 0);
  assert.equal(await page.locator("#cee-analytics-consent a").getAttribute("href"), "https://example.invalid/privacy");
  await page.click("#cee-analytics-choice-settings");
  assert.equal(await page.locator("#cee-analytics-choice-necessary").isChecked(), true);
  assert.equal(await page.locator("#cee-analytics-choice-necessary").isDisabled(), true);
  assert.equal(await page.locator("#cee-analytics-choice-app").isChecked(), false);
  assert.equal(await page.locator("#cee-analytics-choice-device").isDisabled(), true);
  assert.equal(await page.locator("#cee-analytics-choice-device").isChecked(), false);
  assert.equal(await page.evaluate(() => localStorage.getItem("cee.analytics.id")), null);
  assert.deepEqual(requests, []);
  assert.equal(await page.locator("#cee-analytics-consent a").getAttribute("href"), "https://example.invalid/privacy");
  assert.equal(await page.locator("#cee-analytics-choice-save").getAttribute("class"), await page.locator("#cee-analytics-choice-reject").getAttribute("class"));

  await page.locator("#cee-analytics-consent label").filter({ has: page.locator("#cee-analytics-choice-app") }).click();
  assert.equal(await page.locator("#cee-analytics-choice-app").isChecked(), true);
  await page.locator("#cee-analytics-choice-country").selectOption("FR");
  await page.click("#cee-analytics-choice-save");
  await page.locator("#cee-analytics-consent").waitFor({ state: "detached" });
  await go(page, "settings");
  assert.equal(await page.locator("#cee-analytics-settings-app").isChecked(), true);
  assert.equal(await page.locator("#cee-analytics-settings-country").inputValue(), "FR");
  await page.waitForFunction(() => !!localStorage.getItem("cee.analytics.id"));
  assert.ok(await page.locator("#cee-analytics-settings-identity").inputValue());
  await page.click("#cee-tab-scripts");
  await page.waitForFunction(() => document.querySelector("#cee-area-scripts")?.hidden === false);
  await page.click("#cee-catalog-snake .ui-card-link");
  await page.locator("#cee-detail-title").waitFor();
  const transferResult = page.waitForRequest(request => request.url().startsWith("https://eu.i.posthog.com/") && request.method() === "POST" && request.postDataJSON()?.event === "transfer_result");
  await h.download(page, () => page.locator("#cee-detail-head").getByRole("button", { name: "Herunterladen" }).click());
  await transferResult;
  const viewed = requests.find(payload => payload.event === "catalog_item_viewed" && payload.properties.item_id === "snake");
  const started = requests.find(payload => payload.event === "transfer_started" && payload.properties.item_id === "snake");
  const result = requests.find(payload => payload.event === "transfer_result" && payload.properties.item_id === "snake");
  assert.ok(viewed, "opening a public plugin detail produces a view");
  assert.ok(started, "downloading produces a transfer attempt");
  assert.equal(result.properties.attempt_id, started.properties.attempt_id);
  assert.equal(result.properties.route, "download");
  assert.equal(result.properties.outcome, "initiated", "a browser download is not a confirmed save or install");
  assert.equal(result.properties.$geoip_country_code, "FR");
  assert.ok(requests.length > 0);
  assert.equal(requests[0].properties.country_source, "user", "the first consented event already respects a manual country");
  assert.equal(requests[0].properties.$geoip_disable, true);
  assert.equal(requests[0].properties.$geoip_country_code, "FR");
  for (const payload of [viewed, started, result]) {
    for (const forbidden of ["name", "filename", "file_name", "path", "title", "source", "$current_url", "$pathname"]) assert.equal(forbidden in payload.properties, false, forbidden);
  }
  await go(page, "settings");
  await page.click("#cee-analytics-settings-reject");
  assert.equal(await page.locator("#cee-analytics-settings-app").isChecked(), false);
  assert.equal(await page.locator("#cee-analytics-settings-country").isDisabled(), true);
  assert.equal(await page.locator("#cee-analytics-settings-country").inputValue(), "");
  assert.equal(await page.evaluate(() => localStorage.getItem("cee.analytics.id")), null);
  const sentBeforeNavigation = requests.length;
  await page.click("#cee-tab-start");
  await page.waitForFunction(() => document.querySelector("#cee-area-start")?.hidden === false);
  assert.equal(requests.length, sentBeforeNavigation);
  await page.reload();
  await page.locator("#cee-tab-start").waitFor();
  assert.equal(await page.locator("#cee-analytics-consent").count(), 0, "withdrawal is remembered");
  assert.deepEqual(page.errors, []);
});

test("declining is remembered and closing grants no consent", async () => {
  const { page, requests } = await configuredPage();
  await page.goto(h.url);
  await page.locator("#cee-analytics-consent").waitFor();
  await page.keyboard.press("Escape");
  await page.locator("#cee-analytics-consent").waitFor({ state: "detached" });
  await page.click("#cee-tab-scripts");
  assert.equal(await page.locator("#cee-analytics-consent").count(), 0, "closing does not nag again in this page load");
  assert.equal(await page.evaluate(() => localStorage.getItem("cee.analytics.id")), null);
  await page.reload();
  await page.locator("#cee-analytics-consent").waitFor();
  await page.click("#cee-analytics-choice-reject");
  await page.reload();
  await page.locator("#cee-tab-start").waitFor();
  assert.equal(await page.locator("#cee-analytics-consent").count(), 0, "decline is remembered across reloads");
  assert.deepEqual(requests, []);
  assert.equal(await page.evaluate(() => localStorage.getItem("cee.analytics.id")), null);
  assert.deepEqual(page.errors, []);
});

for (const item of [
  { feature: "effects", kind: "fx", catalog: "mfx", name: "Big Hall", id: "mfx-big-hall", customName: "PRIVATE-FX" },
  { feature: "modulations", kind: "mod", catalog: "mod", name: "Filter Wobble", id: "mod-filter-wobble", customName: "PRIVATE-MOD" },
]) {
  test(`Baukasten ${item.kind} views and downloads use public IDs while edited copies stay custom`, async () => {
    const { page, requests } = await configuredPage();
    await page.goto(`${h.url}#baukasten`);
    await page.locator("#cee-analytics-consent").waitFor();
    await page.click("#cee-analytics-choice-settings");
    await page.locator("#cee-analytics-consent label").filter({ has: page.locator("#cee-analytics-choice-app") }).click();
    await page.click("#cee-analytics-choice-save");
    await page.locator("#cee-analytics-consent").waitFor({ state: "detached" });
    await go(page, `${item.catalog}-presets`);
    const viewRequest = page.waitForRequest(request => request.url().startsWith("https://eu.i.posthog.com/") && request.method() === "POST" && request.postDataJSON()?.event === "catalog_item_viewed" && request.postDataJSON()?.properties.item_id === item.id);
    await page.locator(`#cee-bk-${item.catalog}-catalog li`, { hasText: item.name }).locator(".ui-card-link").click();
    const view = (await viewRequest).postDataJSON();
    assert.equal(view.properties.feature, item.feature);
    assert.equal(view.properties.item_id, item.id);
    assert.equal(await page.locator("#cee-bk-detail-title").textContent(), item.name);
    if (item.kind === "mod") assert.equal(await page.locator("#cee-bk-detail-load").isDisabled(), true);

    const publicTransfer = page.waitForRequest(request => request.url().startsWith("https://eu.i.posthog.com/") && request.method() === "POST" && request.postDataJSON()?.event === "transfer_result" && request.postDataJSON()?.properties.item_id === item.id);
    await h.download(page, () => page.click("#cee-bk-detail-download"));
    const result = (await publicTransfer).postDataJSON();
    const start = requests.find(payload => payload.event === "transfer_started" && payload.properties.item_id === item.id);
    assert.ok(start);
    assert.equal(result.properties.feature, item.feature);
    assert.equal(result.properties.route, "download");
    assert.equal(result.properties.outcome, "initiated");
    assert.equal(result.properties.attempt_id, start.properties.attempt_id);

    await page.click("#cee-bk-detail-own");
    await page.locator(`#cee-bk-${item.kind}-name`).fill(item.customName);
    const customTransfer = page.waitForRequest(request => request.url().startsWith("https://eu.i.posthog.com/") && request.method() === "POST" && request.postDataJSON()?.event === "transfer_result" && request.postDataJSON()?.properties.item_id === "custom");
    await h.download(page, () => page.click(`#cee-bk-${item.kind}-download`));
    const customResult = (await customTransfer).postDataJSON();
    assert.equal(customResult.properties.feature, item.feature);
    assert.equal(customResult.properties.item_id, "custom");
    assert.equal(customResult.properties.route, "download");
    assert.equal(customResult.properties.outcome, "initiated");
    assert.notEqual(customResult.properties.attempt_id, result.properties.attempt_id);
    assert.doesNotMatch(JSON.stringify(requests), new RegExp(item.customName));
    for (const payload of [view, start, result, customResult]) {
      for (const forbidden of ["name", "filename", "file_name", "path", "title", "source", "$current_url", "$pathname"]) assert.equal(forbidden in payload.properties, false, forbidden);
    }
    assert.deepEqual(page.errors, []);
  });
}

test("beta consent opens the bundled notice before sharing and supports acceptance and withdrawal", async () => {
  const { page, requests } = await configuredPage({ bundled: true });
  await page.goto(h.url);
  const consent = page.locator("#cee-analytics-consent");
  await consent.waitFor();
  await consent.getByRole("button", { name: "Datenschutzerklärung lesen" }).click();
  const notice = page.locator('dialog[aria-labelledby="cee-analytics-privacy-title"]');
  await notice.waitFor();
  await notice.frameLocator("iframe").getByRole("heading", { name: "Datenschutzerklärung für GELUMPE" }).waitFor();
  assert.equal(requests.length, 0);
  await notice.getByRole("button", { name: "Schließen" }).click();
  await consent.locator("#cee-analytics-choice-settings").click();
  await consent.locator("label").filter({ has: page.locator("#cee-analytics-choice-app") }).click();
  await consent.locator("#cee-analytics-choice-save").click();
  await consent.waitFor({ state: "detached" });
  const captured = page.waitForResponse(response => response.url().includes("posthog.com") && response.request().method() === "POST");
  await page.click("#cee-tab-scripts");
  await captured;
  assert.ok(requests.some(payload => payload.event === "page_viewed" && payload.properties.app_version === "1.5.0-beta.12"));
  await go(page, "settings");
  await page.click("#cee-analytics-settings-reject");
  const count = requests.length;
  await page.click("#cee-tab-scripts");
  assert.equal(requests.length, count);
  assert.equal(await page.evaluate(() => localStorage.getItem("cee.analytics.id")), null);
  assert.deepEqual(page.errors, []);
});

test("all consent actions stay side by side and accepting all enables only available analytics", async () => {
  const { page, requests } = await configuredPage();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(h.url);
  const dialog = page.locator("#cee-analytics-consent");
  await dialog.waitFor();
  const buttons = dialog.locator(".cee-analytics-actions > button:visible");
  assert.deepEqual(await buttons.allTextContents(), ["Ablehnen", "Einstellungen", "Alle akzeptieren"]);
  for (const width of [320, 390, 1280]) {
    await page.setViewportSize({ width, height: 844 });
    await page.waitForFunction(() => {
      const row = document.querySelector("#cee-analytics-consent .cee-analytics-actions");
      return row && row.clientWidth > 0;
    });
    const layout = await buttons.evaluateAll(nodes => nodes.map(node => {
      const { x, y, width, right } = node.getBoundingClientRect();
      return { x, y, width, right, overflow: node.scrollWidth > node.clientWidth };
    }));
    assert.equal(new Set(layout.map(button => Math.round(button.y))).size, 1, `one row at ${width}px`);
    assert.equal(new Set(layout.map(button => Math.round(button.width))).size, 1, `equal width at ${width}px`);
    assert.ok(layout.every(button => button.x >= 0 && button.right <= width && !button.overflow), `fits at ${width}px`);
    assert.ok(layout[0].x < layout[1].x && layout[1].x < layout[2].x);
  }
  assert.equal(await dialog.locator("#cee-analytics-choice-app").count(), 0);
  assert.deepEqual(requests, []);
  await dialog.getByRole("button", { name: "Einstellungen", exact: true }).click();
  assert.deepEqual(await buttons.allTextContents(), ["Ablehnen", "Auswahl speichern", "Alle akzeptieren"]);
  assert.equal(await dialog.locator("#cee-analytics-choice-necessary").isChecked(), true);
  assert.equal(await dialog.locator("#cee-analytics-choice-necessary").isDisabled(), true);
  assert.equal(await dialog.locator("#cee-analytics-choice-app").isChecked(), false);
  assert.equal(await dialog.locator("#cee-analytics-choice-device").isChecked(), false);
  assert.deepEqual(requests, []);
  await dialog.getByRole("button", { name: "Zurück", exact: true }).click();
  assert.deepEqual(await buttons.allTextContents(), ["Ablehnen", "Einstellungen", "Alle akzeptieren"]);
  const accepted = page.waitForRequest(request => request.url().startsWith("https://eu.i.posthog.com/") && request.method() === "POST");
  await dialog.getByRole("button", { name: "Alle akzeptieren" }).click();
  await dialog.waitFor({ state: "detached" });
  await accepted;
  await go(page, "settings");
  assert.equal(await page.locator("#cee-analytics-settings-app").isChecked(), true);
  assert.equal(await page.locator("#cee-analytics-settings-device").isChecked(), false);
  assert.equal(await page.locator("#cee-analytics-settings-device").isDisabled(), true);
  const state = await page.evaluate(() => JSON.parse(localStorage.getItem("cee.analytics.consent")));
  assert.equal(state.app, true);
  assert.equal(state.device, false);
  await page.click("#cee-analytics-settings-reject");
  const count = requests.length;
  await page.click("#cee-tab-scripts");
  assert.equal(requests.length, count);
  assert.deepEqual(page.errors, []);
});

test("accessory views, shop clicks, help choices and deduplicated errors respect consent", async () => {
  const { page, requests } = await configuredPage();
  await page.goto(h.url);
  await page.locator("#cee-analytics-consent").waitFor();
  assert.deepEqual(requests, []);
  await page.click("#cee-analytics-choice-accept-all");
  await page.locator("#cee-analytics-consent").waitFor({ state: "detached" });
  const captured = event => page.waitForRequest(request => request.url().startsWith("https://eu.i.posthog.com/")
    && request.method() === "POST" && request.postDataJSON().event === event);
  const impression = captured("accessory_viewed");
  await page.click("#cee-tab-accessories");
  await impression;
  const click = captured("accessory_clicked");
  await page.locator("#cee-accessory-usb a").evaluate(link => {
    link.addEventListener("click", event => event.preventDefault(), { once: true });
    link.click();
  });
  assert.equal((await click).postDataJSON().properties.item_id, "usb");
  await page.click("#cee-tab-rescue");
  const answer = captured("rescue_choice");
  await page.click("#cee-rescue-case-nofile");
  assert.equal((await answer).postDataJSON().properties.answer, "nofile");
  const error = captured("toast_error");
  await page.evaluate(async () => {
    const { toast } = await import("/app/toast.mjs");
    const { text } = await import("/src/text.mjs");
    const message = text("patcher.zip.error", { file: "private.vsb", error: "secret detail" });
    toast(message, "error");
    toast(message, "error");
  });
  const { properties } = (await error).postDataJSON();
  assert.equal(properties.error_code, "patcher.zip.error");
  assert.equal(properties.page, "rescue");
  await go(page, "settings");
  await page.click("#cee-analytics-settings-reject");
  const before = requests.length;
  await page.click("#cee-tab-accessories");
  await page.locator("#cee-accessory-usb a").evaluate(link => {
    link.addEventListener("click", event => event.preventDefault(), { once: true });
    link.click();
  });
  await page.evaluate(async () => (await import("/app/toast.mjs")).toast("private.vsb", "error"));
  assert.equal(requests.length, before);
  assert.equal(requests.filter(r => r.event === "toast_error").length, 1);
  assert.doesNotMatch(JSON.stringify(requests), /private\.vsb|secret detail|thomann\.de/);
  assert.deepEqual(page.errors, []);
});

test("tool attempts emit one result and stop at a withdrawal even after re-consent", async () => {
  const { page, requests } = await configuredPage();
  await page.goto(h.url);
  await page.locator("#cee-analytics-consent").waitFor();
  await page.click("#cee-analytics-choice-accept-all");
  const captures = ["operation_started", "operation_result"].map(event => page.waitForResponse(response => {
    const request = response.request();
    if (!request.url().startsWith("https://eu.i.posthog.com/") || request.method() !== "POST") return false;
    const payload = request.postDataJSON();
    return payload.event === event && payload.properties.feature === "emulator";
  }));
  await page.evaluate(async () => {
    const { beginOperation } = await import("/app/analytics-transfer.mjs");
    const { setConsent } = await import("/app/analytics.mjs");
    const beforeWithdrawal = beginOperation("backup", "create");
    setConsent({ app: false });
    setConsent({ app: true });
    beforeWithdrawal("success");
    const finish = beginOperation("emulator", "start", "e2");
    finish("unavailable");
    finish("success");
  });
  const [started, result] = (await Promise.all(captures)).map(response => response.request().postDataJSON().properties);
  assert.equal(result.feature, "emulator");
  assert.equal(result.outcome, "unavailable");
  assert.equal(requests.filter(e => e.event === "operation_result").length, 1);
  assert.equal(started.attempt_id, result.attempt_id);
});

test("a new catalogue and the sound in the window of its sample are counted without a name", async () => {
  const { page, requests } = await configuredPage();
  await page.goto(`${h.url}#sample-catalog`);
  await page.locator("#cee-analytics-consent").waitFor();
  await page.click("#cee-analytics-choice-accept-all");
  const counted = feature => page.waitForResponse(response => {
    const request = response.request();
    if (!request.url().startsWith("https://eu.i.posthog.com/") || request.method() !== "POST") return false;
    const payload = request.postDataJSON();
    return payload.event === "operation_result" && payload.properties.feature === feature;
  }).then(response => response.request().postDataJSON().properties);
  const made = counted("sample_set");
  await page.click("#cee-cat-new");
  await page.setInputFiles("#cee-add-files", [h.file("Private.wav", toWav16([drumTrack(125, 1, 1)], RATE))]);
  const { step, outcome, count } = await made;
  assert.deepEqual({ step, outcome, count }, { step: "create", outcome: "success", count: 1 });
  const opened = counted("sample_editor");
  await page.locator("#cee-sampleset .cee-sf-row .cee-sf-wave canvas").first().click();
  assert.equal((await opened).outcome, "success");
  assert.doesNotMatch(JSON.stringify(requests), /Private/);
  assert.deepEqual(page.errors, []);
});
