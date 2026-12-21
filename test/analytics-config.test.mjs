import { test } from "node:test";
import assert from "node:assert/strict";
import { analyticsBuildConfig } from "../tools/analytics-config.mjs";

const ready = { GELUMPE_ANALYTICS_ENABLED: "true", GELUMPE_ANALYTICS_PROJECT_KEY: "phc_test", GELUMPE_ANALYTICS_PRIVACY_URL: "https://example.org/privacy", GELUMPE_ANALYTICS_POLICY_VERSION: "2026-12-09", GELUMPE_ANALYTICS_GEOIP_READY: "true" };
test("the public build defaults to disabled and ignores private API credentials", () => {
  assert.deepEqual(analyticsBuildConfig({}, "1.4.11"), { enabled: false, projectKey: "", privacyUrl: "", policyVersion: "", geoipReady: false, appVersion: "1.4.11" });
  assert.doesNotMatch(JSON.stringify(analyticsBuildConfig({ POSTHOG_PERSONAL_API_KEY: "private" }, "1.4.11")), /private/);
});
test("activation requires complete public project settings and explicit GeoIP confirmation", () => {
  assert.equal(analyticsBuildConfig(ready, "1.4.11").enabled, true);
  for (const name of Object.keys(ready)) {
    assert.throws(() => analyticsBuildConfig({ ...ready, [name]: "" }, "1.4.11"), /analytics/i, name);
  }
  assert.throws(() => analyticsBuildConfig({ ...ready, GELUMPE_ANALYTICS_PROJECT_KEY: "phx_personal" }, "1.4.11"), /analytics/i);
});
