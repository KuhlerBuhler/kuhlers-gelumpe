import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";

const read = path => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");
const workflow = read(".github/workflows/fork-check.yml").replace(/\r\n/g, "\n");   // LF also in a checkout with CRLF
const job = name => workflow.match(new RegExp(`\\n  ${name}:\\n([\\s\\S]*?)(?=\\n  [a-z-]+:\\n|$)`))[1];
const condition = name => `\n${job(name)}`.match(/\n    if: >-\n((?:      .*\n)+)|\n    if: (.*)\n/).slice(1).find(Boolean).replace(/\s+/g, " ").trim();
const event = (action, label, fork = true, labels = []) => ({
  github: {
    repository: "KuhlerBuhler/kuhlers-gelumpe",
    event: {
      action, label: { name: label },
      pull_request: { head: { repo: { full_name: fork ? "someone/kuhlers-gelumpe" : "KuhlerBuhler/kuhlers-gelumpe" } }, labels: labels.map(name => ({ name })) },
    },
  },
});
// GitHub's contains() on an array of label names, enough for these conditions
const evaluate = (expr, ctx) => runInNewContext(
  expr.replace(/contains\(github\.event\.pull_request\.labels\.\*\.name, '([^']+)'\)/g, "github.event.pull_request.labels.some(l => l.name === '$1')")
    .replace(/'/g, '"').replace(/ != /g, " !== ").replace(/ == /g, " === "),
  ctx);

test("only the label safe-to-test on a fork's pull request starts the check", () => {
  assert.match(workflow, /pull_request_target:\n\s+types: \[labeled, synchronize, reopened\]/);
  const start = condition("start");
  assert.equal(evaluate(start, event("labeled", "safe-to-test")), true);
  assert.equal(evaluate(start, event("labeled", "automerge")), false);
  assert.equal(evaluate(start, event("labeled", "safe-to-test", false)), false);
  assert.equal(evaluate(start, event("synchronize", undefined)), false);
});

test("a new push or a reopen removes the label", () => {
  const unlabel = condition("unlabel");
  assert.equal(evaluate(unlabel, event("synchronize", undefined, true, ["safe-to-test"])), true);
  assert.equal(evaluate(unlabel, event("reopened", undefined, true, ["safe-to-test"])), true);
  assert.equal(evaluate(unlabel, event("synchronize", undefined, true, [])), false);
  assert.equal(evaluate(unlabel, event("labeled", "safe-to-test", true, ["safe-to-test"])), false);
  assert.match(job("unlabel"), /issues\/\$PR\/labels\/safe-to-test/);
});

test("the trusted jobs never run the fork's code", () => {
  for (const name of ["unlabel", "start", "report"]) {
    const body = job(name);
    assert.doesNotMatch(body, /ref: \$\{\{ (?:github\.event\.pull_request\.head|needs\.start\.outputs\.sha)|pull\/\$PR\/head/, name);
    assert.doesNotMatch(body, /npm (?:ci|install|run)|python|\.venv/, name);
  }
  // the one checkout of the start job is the base branch, without a stored token
  assert.match(job("start"), /- uses: actions\/checkout@v7\n\s+with:\n\s+persist-credentials: false\n/);
});

test("the check gets the labelled head commit, the firmware downloads and no other secret, and writes no cache", () => {
  const verify = job("verify"), esx = job("verify-esx");
  assert.match(verify, /uses: \.\/\.github\/workflows\/firmware-check\.yml/);
  assert.match(esx, /uses: \.\/\.github\/workflows\/esx-firmware-check\.yml/);
  for (const body of [verify, esx]) {
    assert.match(body, /ref: \$\{\{ needs\.start\.outputs\.sha \}\}/);
    assert.match(body, /save-cache: false/);
  }
  assert.match(job("start"), /SHA: \$\{\{ github\.event\.pull_request\.head\.sha \}\}/);
  assert.match(job("start"), /\[ "\$head" != "\$SHA" \]/);
  assert.doesNotMatch(workflow, /secrets: inherit/);
  // six downloads, each passed by name to the check of its device
  const secrets = body => [...body.matchAll(/\$\{\{ secrets\.([A-Z0-9_]+) \}\}/g)].map(m => m[1]).sort();
  assert.deepEqual(secrets(verify), ["E2_VSB_STOCK_URL", "E2_VSB_SYNTH_URL", "E2_VSB_URL"]);
  assert.deepEqual(secrets(esx), ["ESX_BDS_URL", "ESX_BFS_URL", "ESX_BSS_URL"]);
  assert.doesNotMatch(workflow.replace(verify, "").replace(esx, ""), /secrets\./);
});

test("each device's check runs when the pull request touches its paths, and the report closes over both", () => {
  const start = job("start");
  assert.match(start, /filter\(e2Paths\(\)\)/);
  assert.match(start, /filter\(esxPaths\(\)\)/);
  assert.match(start, /run_esx: \$\{\{ steps\.scope\.outputs\.run_esx \}\}/);
  assert.equal(condition("verify"), "needs.start.outputs.run == 'true'");
  assert.equal(condition("verify-esx"), "needs.start.outputs.run_esx == 'true'");
  const report = job("report");
  assert.match(report, /needs: \[start, verify, verify-esx\]/);
  const ctx = (run, run_esx, check = "7") => ({ always: () => true, needs: { start: { outputs: { check, run, run_esx } } } });
  assert.equal(evaluate(condition("report"), ctx("true", "false")), true);
  assert.equal(evaluate(condition("report"), ctx("false", "true")), true);
  assert.equal(evaluate(condition("report"), ctx("false", "false")), false);
  assert.equal(evaluate(condition("report"), ctx("true", "true", "")), false);
  // a check the pull request needs has to pass, one it does not need is skipped
  assert.match(report, /for r in "\$RUN \$VERIFY" "\$RUN_ESX \$VERIFY_ESX"; do/);
  assert.match(report, /"true success" \| "false skipped"\) ;;/);
});

test("a change to .github/ or a label by someone without write access does not run", () => {
  const start = job("start");
  assert.match(start, /grep -q '\^\\\.github\/'/);
  assert.match(start, /collaborators\/\$SENDER\/permission/);
  assert.match(start, /admin\|maintain\|write\) ;;/);
});

test("the shared firmware check writes no cache for unmerged code", () => {
  const shared = read(".github/workflows/firmware-check.yml");
  assert.match(shared, /save-cache:\n\s+type: boolean\n\s+default: true/);
  assert.equal([...shared.matchAll(/save-cache: \$\{\{ inputs\.save-cache \}\}/g)].length, 4, "every firmware input");
  const keep = shared.slice(shared.indexOf("\n  task-cache-save:\n"), shared.indexOf("\n  join:\n"));
  assert.match(keep, /if: \$\{\{ always\(\) && needs\.plan\.result == 'success' && !inputs\.full && inputs\.save-cache \}\}/);
  assert.equal([...shared.matchAll(/actions\/cache\/save@v6/g)].length, 1, "one task cache save");
  assert.match(keep, /actions\/cache\/save@v6/);
  assert.match(shared, /if: \$\{\{ always\(\) && !inputs\.full && inputs\.save-cache \}\}\n\s+uses: actions\/upload-artifact@v7\n\s+with:\n\s+name: task-done-/);
  assert.equal([...shared.matchAll(/save: \$\{\{ inputs\.save-cache \}\}/g)].length, 3, "every Blackfin worker");
  assert.match(read(".github/actions/dsp-worker/action.yml"), /inputs\.build == 'true' && inputs\.save == 'true'/);
  assert.match(read(".github/actions/firmware-input/action.yml"), /cache: \$\{\{ inputs\.save-cache == 'true' && 'npm' \|\| '' \}\}/);
});

test("the ESX-1's firmware check writes no cache for unmerged code", () => {
  const esx = read(".github/workflows/esx-firmware-check.yml").replace(/\r\n/g, "\n");
  assert.match(esx, /save-cache:\n\s+type: boolean\n\s+default: true/);
  assert.equal([...esx.matchAll(/save-cache: \$\{\{ inputs\.save-cache \}\}/g)].length, 2, "every ESX-1 firmware input");
  assert.doesNotMatch(esx, /actions\/cache|upload-artifact/);
  assert.match(read(".github/actions/esx-firmware-input/action.yml"), /cache: \$\{\{ inputs\.save-cache == 'true' && 'npm' \|\| '' \}\}/);
});
