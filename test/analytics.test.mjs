import { test } from "node:test";
import assert from "node:assert/strict";
import { createAnalytics, analyticsReady } from "../site/app/analytics.mjs";
import { FX_CATALOG, MOD_CATALOG } from "../data/fx/catalog.mjs";

const config = { enabled: true, projectKey: "phc_testproject", privacyUrl: "https://example.org/privacy", policyVersion: "2026-12-09", geoipReady: true, appVersion: "1.4.11" };
function fixture(overrides = {}) {
  const data = new Map(), requests = [];
  let serial = 0;
  const storage = { getItem: key => data.get(key) ?? null, setItem: (key, value) => data.set(key, value), removeItem: key => data.delete(key) };
  const client = createAnalytics({ config, storage, uuid: () => `00000000-0000-4000-8000-${String(++serial).padStart(12, "0")}`, fetch: (url, options) => { requests.push({ url, options, body: JSON.parse(options.body) }); return Promise.resolve({ ok: true }); }, ...overrides });
  return { client, data, requests, storage };
}

test("no consent means no identity, event or vendor request, including gameplay", () => {
  const { client, data, requests } = fixture();
  assert.deepEqual(client.getConsent(), { app: false, device: false, decided: false });
  assert.equal(client.track("page_viewed", { page: "scripts" }), false);
  assert.equal(client.track("device_pad", { pad: 1 }), false);
  assert.equal(data.size, 0);
  assert.equal(requests.length, 0);
});

test("configuration fails closed for missing privacy/version/GeoIP review and non-EU hosts", () => {
  for (const change of [{ enabled: false }, { projectKey: "" }, { privacyUrl: "http://example.org/privacy" }, { privacyUrl: "https://name:password@example.org/privacy" }, { policyVersion: "" }, { geoipReady: false }, { host: "https://us.i.posthog.com" }]) {
    assert.equal(analyticsReady({ ...config, ...change }), false, JSON.stringify(change));
    const { client, requests } = fixture({ config: { ...config, ...change } });
    client.setConsent({ app: true, device: true });
    assert.equal(client.track("page_viewed", { page: "scripts" }), false);
    assert.equal(requests.length, 0);
  }
});

test("explicit opt-in uses stable pseudonymous identity and only safe properties", async () => {
  const { client, requests, data } = fixture();
  client.setConsent({ app: true, device: true });
  assert.deepEqual(client.getConsent(), { app: true, device: false, decided: true });
  client.track("catalog_item_viewed", { feature: "plugins", item_id: "snake", path: "/Users/Pascal/private.vsb", filename: "secret.wav", source: "secret", error: new Error("private") });
  client.track("page_viewed", { page: "scripts" });
  assert.equal(requests.length, 2);
  assert.equal(requests[0].url, "https://eu.i.posthog.com/i/v0/e/");
  assert.equal(requests[0].body.properties.distinct_id, requests[1].body.properties.distinct_id);
  assert.ok(data.has("cee.analytics.id"));
  assert.doesNotMatch(JSON.stringify(requests), /private|secret|Pascal/);
  assert.equal(requests[0].options.credentials, "omit");
  assert.equal(requests[0].options.referrerPolicy, "no-referrer");
  assert.equal(requests[0].body.properties.$process_person_profile, false);
  await Promise.resolve();
});

test("private IDs, unknown events, unbounded fields and unknown enum values are excluded", () => {
  const { client, requests } = fixture();
  client.setConsent({ app: true });
  assert.equal(client.track("arbitrary_private_event", { path: "private" }), false);
  assert.equal(client.track("page_viewed", { page: "scripts?secret=1" }), false);
  assert.equal(client.track("transfer_result", { feature: "plugins", route: "/Volumes/private", outcome: "success" }), false);
  client.track("catalog_item_viewed", { feature: "plugins", item_id: "my-secret-plugin" });
  assert.equal(requests.length, 0);
});

test("withdrawal aborts pending requests, removes identity and prevents further sends", () => {
  const { client, requests, data } = fixture({ fetch: (url, options) => { requests.push({ url, options }); return new Promise(() => {}); } });
  client.setConsent({ app: true });
  client.track("page_viewed", { page: "scripts" });
  assert.equal(requests.length, 1);
  client.setConsent({ app: false });
  assert.equal(requests[0].options.signal.aborted, true);
  assert.equal(data.has("cee.analytics.id"), false);
  assert.equal(client.track("page_viewed", { page: "scripts" }), false);
  assert.equal(requests.length, 1);
});

test("reject, opt-in and policy change never resurrect an old identity", () => {
  const { client, requests, storage } = fixture();
  client.setConsent({ app: true });
  client.track("page_viewed", { page: "scripts" });
  const first = client.analyticsIdentity();
  client.setConsent({ app: false });
  client.setConsent({ app: true });
  client.track("page_viewed", { page: "scripts" });
  assert.notEqual(client.analyticsIdentity(), first);
  assert.equal(requests.length, 2);
  const next = createAnalytics({ config: { ...config, policyVersion: "next" }, storage });
  assert.deepEqual(next.getConsent(), { app: false, device: false, decided: false });
  assert.equal(storage.getItem("cee.analytics.id"), null);
});

test("country correction accepts ISO codes and disables IP enrichment for that event", () => {
  const { client, requests } = fixture();
  client.setCountry("DE");
  assert.equal(client.getCountry(), "");
  client.setConsent({ app: true });
  client.setCountry("FR");
  client.setCountry("private");
  assert.equal(client.getCountry(), "FR");
  client.track("page_viewed", { page: "scripts" });
  assert.equal(requests[0].body.properties.$geoip_country_code, "FR");
  assert.equal(requests[0].body.properties.$geoip_disable, true);
  assert.equal(requests[0].body.properties.country_source, "user");
  client.setConsent({ app: false });
  assert.equal(client.getCountry(), "");
});

test("the first consent-triggered event honors country correction atomically", () => {
  const { client, requests } = fixture();
  client.subscribeConsent(choice => { if (choice.app) client.track("page_viewed", { page: "scripts" }); });
  client.setConsent({ app: true, country: "FR" });
  assert.ok(requests.length >= 1);
  assert.ok(requests.every(request => request.body.properties.country_source === "user" && request.body.properties.$geoip_disable === true));
});

test("revoking from an observer cannot leave a later analytics request running", () => {
  const { client, requests } = fixture({ fetch: (url, options) => { requests.push({ url, options }); return new Promise(() => {}); } });
  client.setConsent({ app: true });
  client.subscribeConsent(() => { if (client.analyticsIdentity()) client.setConsent({ app: false }); });
  client.track("page_viewed", { page: "scripts" });
  assert.equal(requests.length, 1);
  assert.equal(requests[0].options.signal.aborted, true);
});

test("blocked storage and failing network do not break app operations or retry", async () => {
  let calls = 0;
  const blocked = { getItem() { throw new Error("blocked"); }, setItem() { throw new Error("blocked"); }, removeItem() { throw new Error("blocked"); } };
  const { client } = fixture({ storage: blocked, fetch: () => { calls++; return Promise.reject(new Error("offline")); } });
  assert.doesNotThrow(() => client.setConsent({ app: true }));
  assert.doesNotThrow(() => client.track("page_viewed", { page: "scripts" }));
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.equal(calls, 1);
});

test("withdrawal in another window clears identity and stops this client", () => {
  const { client, storage } = fixture();
  client.setConsent({ app: true });
  client.track("page_viewed", { page: "scripts" });
  storage.setItem("cee.analytics.consent", JSON.stringify({ version: config.policyVersion, app: false, decided: true }));
  client.refreshConsent();
  assert.equal(client.getConsent().app, false);
  assert.equal(client.analyticsIdentity(), null);
});

test("withdrawal cannot restore an old opt-in when persisting denial fails", () => {
  const { client, storage } = fixture();
  client.setConsent({ app: true });
  client.track("page_viewed", { page: "scripts" });
  storage.setItem = () => { throw new Error("quota"); };
  client.setConsent({ app: false });
  const restored = createAnalytics({ config, storage });
  assert.equal(restored.getConsent().app, false);
  assert.equal(restored.track("page_viewed", { page: "scripts" }), false);
});

test("readable but immutable storage cannot restore an earlier opt-in while blocked", () => {
  const { client, storage } = fixture();
  client.setConsent({ app: true });
  storage.setItem = storage.removeItem = () => { throw new Error("immutable"); };
  assert.equal(client.setConsent({ app: false }).persisted, false);
  const restored = createAnalytics({ config, storage });
  assert.equal(restored.getConsent().app, false);
});

test("a new session choice never reuses a withdrawn ID left in immutable storage", () => {
  const { client, storage } = fixture();
  client.setConsent({ app: true });
  client.track("page_viewed", { page: "scripts" });
  const first = client.analyticsIdentity();
  storage.setItem = storage.removeItem = () => { throw new Error("immutable"); };
  client.setConsent({ app: false });
  client.setConsent({ app: true });
  client.track("page_viewed", { page: "scripts" });
  assert.notEqual(client.analyticsIdentity(), first);
});

test("every public effect and modulation has a distinct durable catalog ID that is measurable", () => {
  const items = [...FX_CATALOG, ...MOD_CATALOG];
  const ids = items.map(item => item.id);
  assert.ok(ids.every(id => typeof id === "string" && /^[a-z0-9-]+$/.test(id)));
  assert.equal(new Set(ids).size, items.length);
  const { client, requests } = fixture();
  client.setConsent({ app: true });
  for (const item of [FX_CATALOG[0], MOD_CATALOG[0]]) {
    assert.equal(client.track("catalog_item_viewed", { feature: item.kind === "mod" ? "modulations" : "effects", item_id: item.id }), true);
  }
  assert.equal(requests.length, 2);
  assert.equal(requests[0].body.properties.item_id, FX_CATALOG[0].id);
  assert.equal(requests[1].body.properties.item_id, MOD_CATALOG[0].id);
});

test("physical and emulator sessions remain explicitly distinguishable without device names", () => {
  for (const connection of ["real_device", "emulator", "none"]) {
    const { client, requests } = fixture({ context: () => ({ connection, model: "blue", firmware_version: "2.02", language: "cs", device_name: "private-device" }) });
    client.setConsent({ app: true });
    client.track("page_viewed", { page: "device" });
    assert.equal(requests[0].body.properties.connection, connection);
    assert.equal(requests[0].body.properties.language, "cs");
    assert.equal(requests[0].body.properties.model, "blue");
    assert.doesNotMatch(JSON.stringify(requests), /private-device|device_name/);
  }
});

test("tabs opened before consent share one identity across opt-in and withdrawal", () => {
  const { client: first, storage } = fixture();
  const { client: second, requests } = fixture({ storage, uuid: () => "11111111-1111-4111-8111-111111111111" });
  first.setConsent({ app: true });
  first.track("page_viewed", { page: "scripts" });
  second.refreshConsent();
  second.track("page_viewed", { page: "scripts" });
  const initial = first.analyticsIdentity();
  assert.equal(second.analyticsIdentity(), initial);
  assert.equal(requests[0].body.properties.distinct_id, initial);
  first.setConsent({ app: false });
  second.refreshConsent();
  assert.equal(second.analyticsIdentity(), null);
  first.setConsent({ app: true });
  first.track("page_viewed", { page: "scripts" });
  second.refreshConsent();
  second.track("page_viewed", { page: "scripts" });
  assert.notEqual(first.analyticsIdentity(), initial);
  assert.equal(second.analyticsIdentity(), first.analyticsIdentity());
});

test("only catalogued products, help answers and error keys can reach analytics", () => {
  const { client, requests } = fixture();
  client.setConsent({ app: true });
  for (const page of ["accessories", "backups", "card", "account", "profile"]) {
    assert.equal(client.track("page_viewed", { page }), true);
  }
  assert.equal(client.track("accessory_viewed", { item_id: "reader" }), false);
  assert.equal(client.track("accessory_clicked", { item_id: "https://private.example/" }), false);
  assert.equal(client.track("rescue_choice", { topic: "start", answer: "my private question" }), false);
  assert.equal(client.track("rescue_choice", { topic: "start", answer: "nofile", query: "private" }), true);
  assert.equal(client.track("toast_error", { error_code: "private.wav", topic: "private" }), true);
  const last = requests.at(-1).body.properties;
  assert.equal(last.error_code, "unclassified");
  assert.equal(last.topic, "app");
  assert.equal(last.page, "profile");
  assert.doesNotMatch(JSON.stringify(requests), /private/);
});

test("consent from before the expanded analytics scope cannot authorize new events", () => {
  const { storage, data } = fixture();
  storage.setItem("cee.analytics.consent", JSON.stringify({ version: config.policyVersion, app: true, decided: true }));
  storage.setItem("cee.analytics.id", "00000000-0000-4000-8000-000000000001");
  const { client, requests } = fixture({ storage });
  assert.equal(client.getConsent().decided, false);
  assert.equal(data.has("cee.analytics.id"), false);
  assert.equal(client.track("page_viewed", { page: "start" }), false);
  assert.deepEqual(requests, []);
});

test("only the public website emits sanitized PostHog pageviews and rotates its session after withdrawal", t => {
  t.after(() => { delete globalThis.location; });
  globalThis.location = { origin: "https://gelumpe.morgenschiss.de", hostname: "gelumpe.morgenschiss.de", href: "https://gelumpe.morgenschiss.de/?private=1#secret" };
  const { client, requests } = fixture();
  client.setConsent({ app: true });
  client.track("page_viewed", { page: "start" });
  client.track("page_viewed", { page: "accessories" });
  const views = () => requests.filter(r => r.body.event === "$pageview").map(r => r.body.properties);
  assert.equal(views().length, 2);
  assert.equal(views()[1].$current_url, "https://gelumpe.morgenschiss.de/accessories");
  assert.match(views()[0].$session_id, /^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
  assert.equal(views()[0].$session_id, views()[1].$session_id);
  assert.doesNotMatch(JSON.stringify(requests), /private|secret/);
  client.setConsent({ app: false });
  client.track("page_viewed", { page: "rescue" });
  client.setConsent({ app: true });
  client.track("page_viewed", { page: "rescue" });
  assert.equal(views().length, 3);
  assert.notEqual(views()[2].$session_id, views()[0].$session_id);
  globalThis.location.origin = "http://localhost:8737";
  client.track("page_viewed", { page: "scripts" });
  assert.equal(views().length, 3);
});

test("login analytics require consent and accept only a fixed status and successful sign-in", () => {
  const { client, requests } = fixture();
  const privateData = { discord_id: "private-profile", token: "private-token", user: { name: "private-name" } };
  assert.equal(client.track("account_sign_in", privateData), false);
  assert.equal(client.track("account_state_observed", { account_state: "signed_in" }), false);
  client.setConsent({ app: true });
  assert.equal(client.track("page_viewed", { page: "start", account_state: "unknown", ...privateData }), true);
  assert.equal(client.track("account_state_observed", { account_state: "signed_in", ...privateData }), true);
  assert.equal(client.track("account_sign_in", privateData), true);
  assert.equal(client.track("account_state_observed", { account_state: "private-profile" }), false);
  assert.deepEqual(requests.map(r => [r.body.event, r.body.properties.account_state]), [
    ["page_viewed", "unknown"], ["account_state_observed", "signed_in"], ["account_sign_in", undefined],
  ]);
  assert.doesNotMatch(JSON.stringify(requests), /private/);
  client.setConsent({ app: false });
  assert.equal(client.track("account_sign_in"), false);
});

test("tool operation metadata accepts built-in categories and strips user data", async () => {
  const { client, requests } = fixture();
  client.setConsent({ app: true });
  const attempt_id = "00000000-0000-4000-8000-000000000001";
  for (const [feature, step, item_id] of [
    ["sample_generator", "generate", "shot-kick"], ["sample_generator", "download", "sound-sfx"],
    ["stems", "split", "stems-4"], ["sample_editor", "open"], ["sample_set", "create"], ["usb_sound", "record"],
    ["backup", "create"], ["emulator", "start", "esx"],
  ]) {
    const data = { feature, step, item_id, attempt_id, filename: "private-name.wav", prompt: "private-prompt" };
    assert.equal(client.track("operation_started", data), true, feature);
    assert.equal(client.track("operation_result", { ...data, outcome: "success" }), true, feature);
    await new Promise(resolve => setImmediate(resolve));
  }
  assert.equal(client.track("operation_result", { feature: "sample_generator", step: "generate", item_id: "private-prompt", outcome: "success" }), false);
  assert.equal(client.track("transfer_result", { feature: "sample_set", route: "emulator", outcome: "success" }), true);
  assert.doesNotMatch(JSON.stringify(requests), /private/);
});
