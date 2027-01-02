import { test } from "node:test";
import assert from "node:assert/strict";
import { errorLines, lastRuns, outcome } from "../tools/gel.mjs";

test("gel: a check that ran again counts once, with its last run", () => {
  const runs = lastRuns([
    { workflowName: "Test", name: "unit", conclusion: "SUCCESS", startedAt: "2027-01-02T02:00:00Z" },
    { workflowName: "Test", name: "unit", conclusion: "FAILURE", startedAt: "2027-01-02T01:00:00Z" },
    { workflowName: "Test", name: "browser", conclusion: "", status: "IN_PROGRESS", startedAt: "2027-01-02T01:00:00Z" },
  ]);
  assert.deepEqual(runs.map(run => [run.name, outcome(run)]).sort(), [["browser", ""], ["unit", "SUCCESS"]]);
});

test("gel: the log of a red check is cut down to its errors, without time stamps and colours", () => {
  const stamp = "2027-01-02T01:02:03.1234567Z ";
  const log = [...Array.from({ length: 50 }, (_, i) => `ok ${i + 1} - fine`), "\u001b[31mnot ok 51 - the knob\u001b[0m", "  expected: 1", ...Array.from({ length: 50 }, () => "later")];
  const lines = errorLines(log.map(line => stamp + line).join("\n"));
  assert.deepEqual(lines.slice(0, 4), ["ok 49 - fine", "ok 50 - fine", "not ok 51 - the knob", "  expected: 1"]);
  assert.equal(lines.length, 10);
  assert.deepEqual(errorLines(log.join("\n"), 3).length, 3);
});
