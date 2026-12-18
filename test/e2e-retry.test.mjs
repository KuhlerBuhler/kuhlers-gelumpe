import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { retryPlan, MAX_RETRIED } from "../tools/ci/e2e-retry.mjs";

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

test("too many failures or a failure without a file are not run again", () => {
  assert.equal(retryPlan(Array.from({ length: MAX_RETRIED + 1 }, (_, i) => line("/r/a.mjs", `t${i}`, "test"))), null);
  assert.equal(retryPlan([line(null, "t", "test")]), null);
  assert.equal(retryPlan([""]), null);
});

test("the browser shards of test.yml run through the retry", () => {
  const yml = readFileSync(new URL("../.github/workflows/test.yml", import.meta.url), "utf8");
  assert.match(yml, /node tools\/ci\/e2e-retry\.mjs \$\{\{ matrix\.part \}\}\/4/);
});
