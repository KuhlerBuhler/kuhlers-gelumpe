import { test } from "node:test";
import assert from "node:assert/strict";
import { analyticsBuildConfig } from "../tools/analytics-config.mjs";
import { verifyAnalyticsBuild } from "../tools/verify-analytics-build.mjs";
import { BUNDLED_PRIVACY_URL } from "../src/analytics-config.mjs";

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

test("CI beta activation is confined to beta versions and requires the complete configuration", () => {
  const env = { ...ready, GELUMPE_ANALYTICS_BETA_ENABLED: "true", GELUMPE_ANALYTICS_PRIVACY_URL: "" };
  const beta = "1.5.0-beta.12";
  const config = analyticsBuildConfig(env, beta);
  assert.equal(config.enabled, true);
  assert.equal(config.privacyUrl, BUNDLED_PRIVACY_URL);
  assert.equal(analyticsBuildConfig(env, "1.5.0").enabled, false);
  assert.equal(analyticsBuildConfig({ ...env, GELUMPE_ANALYTICS_BETA_ENABLED: "" }, beta).enabled, false);
  assert.throws(() => analyticsBuildConfig({ ...env, GELUMPE_ANALYTICS_PROJECT_KEY: "" }, beta), /analytics/i);
  assert.throws(() => verifyAnalyticsBuild(config, env, beta, false), /notice/i);
  assert.throws(() => verifyAnalyticsBuild({ ...config, enabled: false }, env, beta, true), /configuration/i);
  assert.doesNotThrow(() => verifyAnalyticsBuild(config, env, beta, true));
});

test("only the fixed bundled notice or a valid HTTPS URL is accepted", () => {
  for (const privacyUrl of ["./other.html", "//example.com/privacy", "file:///tmp/privacy.html", "http://example.org/privacy"]) {
    assert.throws(() => analyticsBuildConfig({ ...ready, GELUMPE_ANALYTICS_PRIVACY_URL: privacyUrl }), /analytics/i);
  }
});
