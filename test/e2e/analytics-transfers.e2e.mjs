import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { setUp } from "./harness.mjs";

let h;
before(async () => { h = await setUp(); });
after(async () => { await h.tearDown(); });

async function configuredPage() {
  const page = await h.page();
  const requests = [];
  await page.route("**/app/analytics-config.mjs", route => route.fulfill({
    status: 200, contentType: "text/javascript",
    body: `export const ANALYTICS_CONFIG = ${JSON.stringify({ enabled: true, projectKey: "phc_abcdefghijklmnopqrstuvwxyz0123456789ABCDEFGHIJKLMN", privacyUrl: "https://example.invalid/privacy", policyVersion: "analytics-transfers-v1", geoipReady: true, appVersion: "1.4.11" })};`,
  }));
  await page.route("https://eu.i.posthog.com/**", async route => {
    if (route.request().method() === "POST") requests.push(route.request().postDataJSON());
    await route.fulfill({ status: 200, contentType: "application/json", headers: { "access-control-allow-origin": "*" }, body: "{\"status\":1}" });
  });
  await page.goto(h.url);
  await page.locator("#cee-analytics-consent").waitFor();
  await page.locator("#cee-analytics-consent label").filter({ has: page.locator("#cee-analytics-choice-app") }).click();
  await page.click("#cee-analytics-choice-save");
  await page.locator("#cee-analytics-consent").waitFor({ state: "detached" });
  return { page, requests };
}

function resultRequest(page, feature, route) {
  return page.waitForRequest(request => {
    if (!request.url().startsWith("https://eu.i.posthog.com/") || request.method() !== "POST") return false;
    const payload = request.postDataJSON();
    return payload.event === "transfer_result" && payload.properties.feature === feature && payload.properties.route === route;
  }).then(async request => { await request.response(); return request; });
}

function assertTransfer(requests, feature, route, outcome, connection) {
  const started = requests.filter(p => p.event === "transfer_started" && p.properties.feature === feature);
  const results = requests.filter(p => p.event === "transfer_result" && p.properties.feature === feature);
  assert.equal(started.length, 1, "one attempt reaches PostHog");
  assert.equal(results.length, 1, "one terminal result reaches PostHog");
  assert.equal(results[0].properties.attempt_id, started[0].properties.attempt_id);
  assert.equal(results[0].properties.route, route);
  assert.equal(results[0].properties.outcome, outcome);
  if (connection) assert.equal(results[0].properties.connection, connection);
  assert.doesNotMatch(JSON.stringify([...started, ...results]), /Private|Volumes|Users|secret|filename|file_name|\"path\"|\"bytes\"|\"source\"/);
  return results[0];
}

for (const route of ["usb", "sd"]) test(`a real plugin catalog action reports one successful ${route} transfer without private metadata`, async () => {
  const { page, requests } = await configuredPage();
  await page.click("#cee-tab-scripts");
  await page.evaluate(async route => {
    const { scriptsPanel } = await import("/app/scripts.mjs");
    const { BLECH } = await import("/src/protocol.mjs");
    const { setAnalyticsContext } = await import("/app/analytics.mjs");
    window.__transferWrites = [];
    let session = null;
    if (route === "usb") {
      session = {
        device: { model: 0x24 },
        exclusive: operation => operation(),
        sender: {
          blechInfo: async () => ({ flags: BLECH.FLAG_FILE | BLECH.FLAG_PLUGIN, maxBlock: 512 }),
          pluginWrite: async (bytes, name) => { window.__transferWrites.push({ name, length: bytes.length }); },
        },
      };
      setAnalyticsContext({ model: "red", firmware_version: "2.02", connection: "real_device" });
    } else {
      window.__TAURI__ = { core: { invoke: async (command, args) => {
        if (command === "blech_cards") return [{ root: "/Volumes/PrivateCard", volume: "Private card" }];
        if (command === "blech_card_write") { window.__transferWrites.push(args); return "/Volumes/PrivateCard/KORG/blechtribe/Plugin/snake.blech"; }
        return [];
      } } };
      setAnalyticsContext({ connection: "none" });
    }
    scriptsPanel(document.getElementById("cee-scripts"), { session: () => session });
  }, route);
  await page.click("#cee-catalog-snake .ui-card-link");
  const send = page.locator("#cee-detail-head").getByRole("button", { name: route === "usb" ? "Aufs Gerät" : "Auf die Karte", exact: true });
  await send.waitFor();
  const result = resultRequest(page, "plugins", route);
  await send.click();
  await result;
  const payload = assertTransfer(requests, "plugins", route, "success", route === "usb" ? "real_device" : "none");
  assert.equal(payload.properties.item_id, "snake");
  assert.equal(await page.evaluate(() => window.__transferWrites.length), 1, "the real UI reached the mocked destination once");
  assert.ok(await page.evaluate(() => window.__transferWrites[0].length ?? window.__transferWrites[0].bytes.length) > 0);
  await page.click("#cee-detail-copy");
  assert.equal(await page.locator("#cee-script-name").inputValue(), "snake");
  await page.evaluate(() => {
    const view = document.getElementById("cee-script-editor").view;
    view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: 'korg.onEvent("frame", () => { korg.display.clear(); });' } });
  });
  await page.click("#cee-script-preview");
  const probe = page.waitForRequest(request => request.url().startsWith("https://eu.i.posthog.com/") && request.method() === "POST" && request.postDataJSON()?.event === "operation_result" && request.postDataJSON()?.properties.step === "probe");
  await page.click("#cee-script-probe");
  assert.equal((await probe).postDataJSON().properties.item_id, "custom");
  await page.click("#cee-plugin-run-close:visible");
  const customResult = resultRequest(page, "plugins", route);
  await page.click("#cee-script-usb");
  const customPayload = (await customResult).postDataJSON();
  assert.equal(customPayload.properties.item_id, "custom");
  assert.equal(customPayload.properties.outcome, "success");
  assert.equal(await page.evaluate(() => window.__transferWrites.length), 2);
  assert.deepEqual(page.errors, []);
});

test("the actual Doom download anchor produces one initiated download, not duplicate transfer events", async () => {
  const { page, requests } = await configuredPage();
  await page.click("#cee-tab-doom");
  const result = resultRequest(page, "doom", "download");
  await h.download(page, () => page.click("#cee-doom-bin"));
  await result;
  assertTransfer(requests, "doom", "download", "initiated");
  assert.deepEqual(page.errors, []);
});

test("the actual Doom anchor preserves confirmed native saving with one transfer", async () => {
  const { page, requests } = await configuredPage();
  await page.evaluate(() => {
    window.__nativeSaves = 0;
    window.__GELUMPE_MOBILE = { platform: "android" };
    window.__TAURI__ = { core: { invoke: async command => {
      if (command === "file_save") { window.__nativeSaves++; return "/Users/Private/secret/doom.bin"; }
      return [];
    } } };
  });
  await page.click("#cee-tab-doom");
  const result = resultRequest(page, "doom", "file_picker");
  await page.click("#cee-doom-bin");
  await result;
  assertTransfer(requests, "doom", "file_picker", "success");
  assert.equal(await page.evaluate(() => window.__nativeSaves), 1);
  assert.deepEqual(page.errors, []);
});
