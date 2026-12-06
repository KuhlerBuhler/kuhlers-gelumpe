import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { dirname, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { runInNewContext } from "node:vm";
import { ESX_PATHS } from "../tools/ci/verify-scope.mjs";
import { joinResults, readResults, verifiedText } from "../tools/verify-patches.mjs";

const entry = (input, output, date = "2026-10-01") => ({ input, output, set: "blech", checks: 500, date });

test("without --merge the file holds only the files checked now", () => {
  const old = [entry("aa", "11"), entry("bb", "22")];
  assert.deepEqual(joinResults(old, [entry("cc", "33", "2026-10-26")]), [entry("cc", "33", "2026-10-26")]);
});

test("--merge keeps the other inputs and replaces the one checked now", () => {
  const old = [entry("cc", "33"), entry("aa", "11")];
  const fresh = [entry("aa", "12", "2026-10-26")];
  assert.deepEqual(joinResults(old, fresh, { merge: true }), [entry("aa", "12", "2026-10-26"), entry("cc", "33")]);
});

test("a pair that passed before keeps its date, so a run without changes leaves the file as it was", () => {
  const old = [entry("aa", "11"), entry("bb", "22")];
  const fresh = [entry("bb", "22", "2026-10-26"), entry("aa", "11", "2026-10-26")];
  assert.equal(verifiedText(joinResults(old, fresh)), verifiedText(old));
  assert.equal(joinResults(old, [{ ...entry("aa", "11", "2026-10-26"), checks: 501 }])[0].date, "2026-10-26");
});

test("the written file reads back, anything else is refused", () => {
  const results = [entry("aa", "11")];
  assert.deepEqual(readResults(verifiedText(results)), results);
  assert.throws(() => readResults(JSON.stringify({ format: "other", version: 1, results })), /not a gelumpe-verified file/);
});

const root = fileURLToPath(new URL("../", import.meta.url));

/** Files that only hold texts: a change to them changes no patched copy and no check result, so it starts no run. */
const TEXT_ONLY = ["src/text.mjs", "site/app/i18n-de.mjs"];

/** The repo files `file` loads, itself included, following relative imports. */
function imports(file, seen = new Set()) {
  if (seen.has(file)) return seen;
  seen.add(file);
  for (const m of readFileSync(file, "utf8").matchAll(/(?:from|import\()\s*["'](\.[^"']+)["']/g)) {
    const next = resolve(dirname(file), m[1]);
    if (existsSync(next)) imports(next, seen);
  }
  return seen;
}

test("the Verify patches workflow runs on a pull request that changes anything verify-patches.mjs loads", () => {
  const workflow = readFileSync(`${root}.github/workflows/verify-patches.yml`, "utf8");
  const block = workflow.match(/^ {4}paths:\n((?: {6}- .*\n)+)/m)[1];
  const globs = [...block.matchAll(/- "([^"]+)"/g)].map(m => m[1]);
  const re = g => new RegExp(`^${g.replace(/[.+?^${}()|[\]\\]/g, "\\$&").replace(/\*\*/g, "\0").replace(/\*/g, "[^/]*").replace(/\0/g, ".*")}$`);
  const take = globs.filter(g => !g.startsWith("!")).map(re);
  const drop = globs.filter(g => g.startsWith("!")).map(g => re(g.slice(1)));
  const runs = f => take.some(r => r.test(f)) && !drop.some(r => r.test(f));
  const loaded = [...imports(`${root}tools/verify-patches.mjs`)].map(f => relative(root, f));
  assert.ok(loaded.includes("src/patch.mjs"));
  assert.deepEqual(loaded.filter(f => !runs(f) && !TEXT_ONLY.includes(f)), []);
  for (const f of ["data/patches/blech.json", "tools/emu/check.py", "tools/patch/pad_colors.py", "data/synth-map/dice.json", "tools/ci/verify-scope.mjs"]) assert.ok(runs(f), f);
  assert.ok(!runs("data/patches/verified.json"), "its own commit must not start it again");
});

test("the ESX-1's check runs beside the Electribe 2's, each for its own paths, and patches needs both", () => {
  const workflow = readFileSync(`${root}.github/workflows/verify-patches.yml`, "utf8").replace(/\r\n/g, "\n");
  // a push starts it for all it is made of: every entry of ESX_PATHS is under `paths:`, itself or in a folder there
  const globs = [...workflow.match(/^ {4}paths:\n((?: {6}- .*\n)+)/m)[1].matchAll(/- "([^"]+)"/g)].map(m => m[1]);
  assert.deepEqual(ESX_PATHS.filter(g => !globs.includes(g) && !globs.some(p => p.endsWith("/**") && g.startsWith(p.slice(0, -2)))), []);
  for (const g of ["tools/esx/**", "test/esx-*.test.mjs", ".github/workflows/esx-firmware-check.yml", ".github/actions/esx-firmware-input/**"]) {
    assert.ok(globs.includes(g), g);
  }
  const job = name => workflow.match(new RegExp(`\\n  ${name}:\\n([\\s\\S]*?)(?=\\n  [a-z-]+:\\n|$)`))[1];
  const condition = name => job(name).match(/\n    if: >-\n((?:      .*\n)+)/)[1].replace(/\s+/g, " ").trim();
  // GitHub's expressions as JavaScript: strings in double quotes, == and != strict
  const evaluate = (expr, ctx) => runInNewContext(expr.replace(/'/g, '"').replace(/ != /g, " !== ").replace(/ == /g, " === "), ctx);
  // the fork rule of verify, on the ESX-1's own answer
  assert.equal(condition("verify-esx"), condition("verify").replace("needs.ref.outputs.run ==", "needs.ref.outputs.run_esx =="));
  for (const [run_esx, event_name, fork, expected] of [
    ["true", "pull_request", false, true],
    ["true", "pull_request", true, false],
    ["false", "pull_request", false, false],
    ["true", "push", false, true],
  ]) {
    const repo = fork ? "someone/kuhlers-gelumpe" : "KuhlerBuhler/kuhlers-gelumpe";
    const ctx = { needs: { ref: { outputs: { run_esx } } },
      github: { event_name, repository: "KuhlerBuhler/kuhlers-gelumpe", event: { pull_request: { head: { repo: { full_name: repo } } } } } };
    assert.equal(evaluate(condition("verify-esx"), ctx), expected, `${run_esx} ${event_name} ${fork}`);
  }
  assert.match(job("verify-esx"), /uses: \.\/\.github\/workflows\/esx-firmware-check\.yml\n\s+with:\n\s+ref: \$\{\{ needs\.ref\.outputs\.sha \}\}/);
  // the ref job answers for each device from the same list of files, the pull request's
  const paths = job("ref").split("- id: paths\n")[1].split("\n      - ")[0];
  assert.match(paths, /^        if: github\.event_name == 'pull_request'\n/);
  assert.match(paths, /pulls\/\$PR\/files/);
  assert.match(paths, /filter\(e2Paths\(\)\)[\s\S]*echo "run=false"[\s\S]*filter\(esxPaths\(\)\)[\s\S]*echo "run_esx=false"/);
  // A push to develop runs both checks, as the Electribe 2's always did: no step narrows it, so the run of a newer push,
  // which cancels the older one's, checks all of it again. A run by hand checks the Electribe 2's patch set for
  // verified.json, and the ESX-1 has neither.
  const steps = job("ref").split("\n    steps:\n")[1].split(/\n      - /);
  const output = name => job("ref").match(new RegExp(`\\n      ${name}: \\$\\{\\{ (.*) \\}\\}\\n`))[1];
  for (const [event_name, run, run_esx] of [["push", "true", "true"], ["workflow_dispatch", "true", "false"]]) {
    const github = { event_name };
    const narrows = steps.filter(s => /\brun(_esx)?=false/.test(s) && evaluate(s.match(/(?:^|\n\s+)if: (.*)\n/)?.[1] ?? "true", { github }));
    assert.deepEqual(narrows, [], `no step narrows a ${event_name}`);
    const ctx = { github, steps: { own: { outputs: {} }, paths: { outputs: {} } } };
    assert.equal(evaluate(output("run"), ctx), run, event_name);
    assert.equal(evaluate(output("run_esx"), ctx), run_esx, event_name);
    assert.equal(evaluate(condition("verify-esx"), { ...ctx, needs: { ref: { outputs: { run_esx } } } }), run_esx === "true", event_name);
  }
  // a check the change does not need is skipped and fails nothing; one it needs has to pass
  const gate = job("patches");
  assert.match(gate, /needs: \[ref, verify, verify-esx\]/);
  assert.match(gate, /if \[ "\$RUN" = false \] && \[ "\$RUN_ESX" = false \]; then echo "nothing to check"; exit 0; fi/);
  assert.match(gate, /\[ "\$RUN" = false \] \|\| \[ "\$VERIFY" = success \]/);
  assert.match(gate, /\[ "\$RUN_ESX" = false \] \|\| \[ "\$VERIFY_ESX" = success \]/);
});
