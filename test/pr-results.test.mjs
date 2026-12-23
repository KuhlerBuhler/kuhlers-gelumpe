import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { choose, mergedPull, passedRuns } from "../tools/ci/pr-results.mjs";
import { workflowPaths } from "../tools/ci/verify-scope.mjs";

const REPO = "KuhlerBuhler/kuhlers-gelumpe";
const SHA = "a".repeat(40);
const pull = (over = {}) => ({
  number: 7, merged_at: "2026-12-22T01:49:42Z", created_at: "2026-12-21T18:00:00Z", merge_commit_sha: SHA,
  head: { ref: "fix/x", repo: { full_name: REPO } }, ...over,
});
const run = (id, over = {}) => ({
  id, event: "pull_request", conclusion: "success", path: ".github/workflows/verify-patches.yml", head_branch: "fix/x",
  head_repository: { full_name: REPO }, created_at: `2026-12-21T${id}:00:00Z`, ...over,
});

test("only the merged pull request that made the commit counts, and none from a fork", () => {
  const open = pull({ number: 8, merged_at: null });
  const other = pull({ number: 9, merge_commit_sha: "b".repeat(40) });
  assert.equal(mergedPull([open, other, pull()], SHA, REPO).number, 7);
  assert.equal(mergedPull([open, other], SHA, REPO), undefined);
  assert.equal(mergedPull([pull({ head: { ref: "fix/x", repo: { full_name: "someone/fork" } } })], SHA, REPO), undefined);
  assert.equal(mergedPull([pull({ head: { ref: "fix/x", repo: null } })], SHA, REPO), undefined);
});

test("only passed runs of this workflow on the pull request's own branch count, newest first", () => {
  const runs = [
    run(19), run(21), run(20, { conclusion: "failure" }), run(22, { path: ".github/workflows/test.yml" }),
    run(23, { head_repository: { full_name: "someone/fork" } }), run(18, { head_branch: "fix/y" }), run(17), run(16, { event: "push" }),
  ];
  assert.deepEqual(passedRuns(runs, pull(), REPO).map(r => r.id), [21, 19], "run 17 is older than the pull request");
});

test("the check is skipped only for the same key; the task results come from the newest run that has some", () => {
  const key = "c".repeat(64);
  const runs = [
    { id: 3, artifacts: [] },
    { id: 2, artifacts: ["task-done-red--8-1", `verify-passed-${"d".repeat(64)}`] },
    { id: 1, artifacts: ["task-done-red--8-1", `verify-passed-${key}`] },
  ];
  assert.deepEqual(choose(runs, key), { passed: 1, results: 2 });
  assert.deepEqual(choose(runs, "e".repeat(64)), { passed: undefined, results: 2 });
  assert.deepEqual(choose([], key), { passed: undefined, results: undefined });
});

test("the push run asks for the pull request's results and falls back to the check", () => {
  const workflow = readFileSync(new URL("../.github/workflows/verify-patches.yml", import.meta.url), "utf8");
  assert.ok(workflowPaths()("tools/ci/pr-results.mjs"));
  const step = workflow.match(/- id: pr\n([\s\S]*?)(?=\n {6}(?:-|#)|\n\n)/)[1];
  assert.match(step, /github\.event_name == 'push'/);
  assert.match(step, /continue-on-error: true/);
  const job = name => workflow.match(new RegExp(`\\n  ${name}:\\n([\\s\\S]*?)(?=\\n  (?:[a-z]+:|#)|$)`))[1];
  assert.match(job("adopt"), /continue-on-error: true/);
  assert.match(job("adopt"), /if: github\.event_name == 'push' && needs\.ref\.outputs\.results/);
  assert.match(job("verify"), /needs: \[ref, adopt\]/);
  assert.match(job("verify"), /!cancelled\(\) && needs\.ref\.result == 'success'/);
  // the marker the push run looks for has the same name as the one a passed pull request leaves
  assert.match(job("patches"), /name: verify-passed-\$\{\{ needs\.ref\.outputs\.key \}\}/);
  // both ends use one cache prefix, so the job task-cache of firmware-check.yml finds the adopted results
  const shared = readFileSync(new URL("../.github/workflows/firmware-check.yml", import.meta.url), "utf8");
  const prefix = shared.match(/restore-keys: (verify-tasks-v\d+-)\$\{\{ matrix\.firmware\.name \}\}\.develop\./)[1];
  assert.ok(job("adopt").includes(`key: ${prefix}\${{ matrix.firmware }}.develop.`));
});
