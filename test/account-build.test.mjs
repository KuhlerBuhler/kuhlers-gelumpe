import { test } from "node:test";
import assert from "node:assert/strict";
import { verifyAccountBuild } from "../tools/verify-account-build.mjs";

const apiBase = "https://morgenschiss.de/api/blechtribe";
test("the beta artifact must contain the requested working login configuration", () => {
  const env = { GELUMPE_ACCOUNT_ENABLED: "true" };
  assert.doesNotThrow(() => verifyAccountBuild({ enabled: true, apiBase }, env));
  assert.throws(() => verifyAccountBuild({ enabled: false, apiBase }, env), /account/i);
  assert.throws(() => verifyAccountBuild({ enabled: true, apiBase: "http://morgenschiss.de/api/blechtribe" }, env), /account/i);
  assert.throws(() => verifyAccountBuild({ enabled: true, apiBase: "https://other.invalid/api/blechtribe" }, env), /account/i);
});
test("a regular artifact must retain the disabled account default", () => {
  assert.doesNotThrow(() => verifyAccountBuild({ enabled: false, apiBase }, {}));
  assert.throws(() => verifyAccountBuild({ enabled: true, apiBase }, {}), /account/i);
});

test("beta versions opt into login and retain an explicit build override", async () => {
  const { accountConfigFromEnv } = await import("../src/account-config.mjs");
  const beta = "1.5.0-beta.42";
  assert.equal(accountConfigFromEnv({}, beta).enabled, true);
  assert.equal(accountConfigFromEnv({ GELUMPE_ACCOUNT_ENABLED: "false" }, beta).enabled, false);
  for (const version of ["", "1.5.0", "1.5.0-rc.1", "1.5.0-beta.invalid"]) {
    assert.equal(accountConfigFromEnv({}, version).enabled, false);
  }
  assert.doesNotThrow(() => verifyAccountBuild({ enabled: true, apiBase }, {}, beta));
  assert.throws(() => verifyAccountBuild({ enabled: false, apiBase }, {}, beta), /account/i);
});
