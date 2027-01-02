import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { retryPlan, MAX_RETRIED } from "../tools/ci/e2e-retry.mjs";
import failedTests from "../tools/ci/failed-tests-reporter.mjs";

const line = (file, name, kind, error = "testCodeFailure") => JSON.stringify({ file, name, kind, error });

test("a failed test runs again by name, its failed suite does not add anything", () => {
  const plan = retryPlan([line("/r/test/e2e/a.e2e.mjs", "power key (asks)", "test"), line("/r/test/e2e/a.e2e.mjs", "suite", "suite", "subtestsFailed"), ""]);
  assert.deepEqual(plan, { whole: [], tests: [{ file: "/r/test/e2e/a.e2e.mjs", names: ["power key (asks)"] }] });
});

test("a failed hook or file runs its whole file again, tests it cancelled are not listed", () => {
  const plan = retryPlan([line("/r/b.mjs", "suite", "suite", "hookFailed"), line("/r/b.mjs", "inner", "test", "cancelledByParent"),
    line("/r/b.mjs", "other", "test"), line("/r/c.mjs", "/r/c.mjs", null)]);
  assert.deepEqual(plan, { whole: ["/r/b.mjs", "/r/c.mjs"], tests: [] });
});

test("a file that failed as a whole is reported as a test named after its path and runs again without a name pattern", () => {
  assert.deepEqual(retryPlan([line("/r/test/e2e/c.e2e.mjs", "test/e2e/c.e2e.mjs", "test")]), { whole: ["/r/test/e2e/c.e2e.mjs"], tests: [] });
  assert.deepEqual(retryPlan([line("/r/c.e2e.mjs", "/r/test/e2e/support/c-suite.mjs", "test")]), { whole: ["/r/c.e2e.mjs"], tests: [] },
    "a hook of a shared suite is named after the suite's file");
});

test("a failed test of a shared suite is tied to the test file that ran it, not to the file that defines it", async () => {
  const event = { type: "test:fail", data: { name: "t", file: "/r/test/e2e/support/parts.mjs", entryFile: "/r/test/e2e/emulator-1.e2e.mjs", details: { type: "test", error: { failureType: "testCodeFailure" } } } };
  let out = "";
  for await (const text of failedTests((async function* () { yield event; })())) out += text;
  assert.deepEqual(retryPlan(out.split("\n")), { whole: [], tests: [{ file: "/r/test/e2e/emulator-1.e2e.mjs", names: ["t"] }] });
  assert.equal(retryPlan([line("/r/test/e2e/support/parts.mjs", "t", "test")]), null, "a support file has no tests of its own: running it would always pass");
});

test("too many failures or a failure without a file are not run again", () => {
  assert.equal(retryPlan(Array.from({ length: MAX_RETRIED + 1 }, (_, i) => line("/r/a.mjs", `t${i}`, "test"))), null);
  assert.equal(retryPlan([line(null, "t", "test")]), null);
  assert.equal(retryPlan([""]), null);
});

test("the browser shards of test.yml run through the retry", () => {
  const yml = readFileSync(new URL("../.github/workflows/test.yml", import.meta.url), "utf8");
  assert.match(yml, /node tools\/ci\/e2e-retry\.mjs \$\{\{ matrix\.part \}\}\/4/);
});
