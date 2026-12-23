import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { runInNewContext } from "node:vm";
import { applyPatches } from "../src/patch.mjs";
import { ESX_PATHS } from "../tools/ci/verify-scope.mjs";
import { casesFor, ESX_SET, esxEntry, esxFiles, esxPair, joinResults, parseOptions, readResults, verifiedText } from "../tools/verify-patches.mjs";
import { makeEsxPart } from "./helpers.mjs";

const entry = (input, output, date = "2026-10-01") => ({ input, output, set: "blech", checks: 500, date });

test("without --merge the file holds only the files checked now", () => {
  const old = [entry("aa", "11"), entry("bb", "22")];
  assert.deepEqual(joinResults(old, [entry("cc", "33", "2026-10-26")]), [entry("cc", "33", "2026-10-26")]);
});

test("without --merge a run replaces only the entries of the device it checked, the Electribe 2's or the ESX-1's", () => {
  const esx = (input, output, date = "2026-12-06") => ({ input, output, set: "blech-esx", checks: 30, date });
  const synth = { ...entry("bb", "22"), set: "blech-synth" };
  const old = [entry("aa", "11"), synth, esx("ee", "55")];
  assert.deepEqual(old.map(esxEntry), [false, false, true]);
  assert.deepEqual(joinResults(old, [entry("cc", "33", "2026-10-26")]), [entry("cc", "33", "2026-10-26"), esx("ee", "55")],
    "a run of the Electribe 2's keeps the ESX-1's entries, and every other entry of the Electribe 2's goes as before");
  assert.deepEqual(joinResults(old, [esx("ff", "66")]), [entry("aa", "11"), synth, esx("ff", "66")], "a run on a folder keeps the Electribe 2's");
  // the workflow's join (--results): each job's file holds its fresh entries and the ESX-1's it kept
  const jobs = [[entry("aa", "12", "2026-12-07"), esx("ee", "55")], [entry("cc", "33", "2026-12-07"), esx("ee", "55")]];
  assert.deepEqual(joinResults(old, jobs.flat()), [entry("aa", "12", "2026-12-07"), entry("cc", "33", "2026-12-07"), esx("ee", "55")]);
  assert.deepEqual(joinResults(old, []), [], "nothing fresh: the list is replaced as it always was");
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

test("Hacktribe for the blue only runs the start scenarios, whatever is selected", () => {
  for (const selected of [null, "all", "menu_cases", ""]) {
    assert.equal(casesFor(selected, true), "");
    assert.equal(casesFor(selected, false), selected);
  }
});

const root = fileURLToPath(new URL("../", import.meta.url));
const sha = bytes => createHash("sha256").update(bytes).digest("hex");

/** A folder with the ESX-1's three files, made up (test/helpers.mjs), and a set of one change to its .BSS. */
function esxFolder() {
  const dir = mkdtempSync(join(tmpdir(), "gelumpe-verify-esx-"));
  const fw = join(dir, "fw");
  mkdirSync(fw);
  const files = { BFS: makeEsxPart("BFS", { size: 0x80000 }), BSS: makeEsxPart("BSS", { size: 0x200000 }), BDS: makeEsxPart("BDS", { size: 0xf0000 }) };
  writeFileSync(join(fw, "ESX0101F.BFS"), files.BFS);
  writeFileSync(join(fw, "esx0102n.bss"), files.BSS);
  writeFileSync(join(fw, "ESX0102D.BDS"), files.BDS);
  const patch = { format: "gelumpe-patch", version: 1, id: "esx-code", name: "ESX code", builds: ["esx"],
    changes: [{ file: 0x150000, bytes: "0009000b", expect: sha(files.BSS.subarray(0x150000, 0x150004)) }] };
  writeFileSync(join(dir, "esx-code.json"), JSON.stringify(patch));
  writeFileSync(join(dir, "set.json"), JSON.stringify({ format: "gelumpe-patch-set", version: 1, id: "blech-esx", name: "BLECH-ESX", patches: [join(dir, "esx-code.json")] }));
  return { dir, fw, files, patch, set: join(dir, "set.json") };
}

test("a folder is the ESX-1's: one .BFS, .BSS and .BDS, in the order of an upload, whatever the case of their names", () => {
  const { dir, fw, files } = esxFolder();
  try {
    assert.deepEqual(esxFiles(fw), files);
    writeFileSync(join(fw, "OTHER.BSS"), files.BSS);
    assert.throws(() => esxFiles(fw), /needs one \.BSS file, found .*OTHER\.BSS/);
    rmSync(join(fw, "OTHER.BSS"));
    rmSync(join(fw, "ESX0102D.BDS"));
    assert.throws(() => esxFiles(fw), /needs one \.BDS file, found none/);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("the ESX-1's entry keys the whole upload before and after, patched with its set, and has no hardware", async () => {
  const { dir, fw, files, patch, set } = esxFolder();
  try {
    const pair = await esxPair(fw, set);
    const res = await applyPatches(files.BSS, [patch]);
    assert.equal(pair.res.ok, true, pair.res.reasons.join(" "));
    assert.deepEqual(pair.res.bytes, res.bytes);
    const upload = bss => Buffer.concat([files.BFS, bss, files.BDS]);
    assert.deepEqual(pair.metadata, { input: sha(upload(files.BSS)), output: sha(upload(res.bytes)), set: "blech-esx" });
    assert.deepEqual(parseOptions([fw, "--esx-set", set]).esxSet, set);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("the ESX-1's set has to be there when it is named, and its id tells its entries", async () => {
  const { dir, fw, set } = esxFolder();
  try {
    await assert.rejects(esxPair(fw, join(dir, "none.json"), () => assert.fail("no note for a named set")), /ENOENT.*none\.json/);
    writeFileSync(set, JSON.stringify({ ...JSON.parse(readFileSync(set, "utf8")), id: "blech" }));
    await assert.rejects(esxPair(fw, set), /the ESX-1's set blech needs an id that ends in -esx/);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

/** verify-patches.mjs on `args`, the load gate off; data/patches/verified.json is put back if the run changed it. */
function verifyRun(args) {
  const verified = join(root, "data/patches/verified.json");
  const read = () => existsSync(verified) ? readFileSync(verified) : null;
  const before = read();
  try {
    const run = spawnSync(process.execPath, [join(root, "tools/verify-patches.mjs"), ...args],
      { encoding: "utf8", env: { ...process.env, GELUMPE_LOAD_GATE: "off" } });
    const after = read();
    return { ...run, unchanged: before === null ? after === null : after !== null && after.equals(before) };
  } finally {
    const after = read();
    if (before === null && after !== null) rmSync(verified);
    if (before !== null && !(after !== null && after.equals(before))) writeFileSync(verified, before);
  }
}

test("without the ESX-1's set a folder gets a note and no entry, and verified.json stays as it was", async t => {
  if (existsSync(join(root, ESX_SET))) return t.skip(`${ESX_SET} is there`);
  const { dir, fw } = esxFolder();
  try {
    const notes = [];
    assert.equal(await esxPair(fw, null, note => notes.push(note)), null);
    assert.match(notes.join("\n"), /no set for the ESX-1 .*blech-esx\.json.*, so no check and no entry/);
    assert.equal(ESX_SET, "data/patches/blech-esx.json");
    for (const args of [[fw], [fw, "--cases", ""]]) {
      const run = verifyRun(args);
      assert.equal(run.status, 0, run.stderr);
      assert.match(run.stdout, /no set for the ESX-1/);
      assert.match(run.stdout, /nothing checked, data\/patches\/verified\.json left as it was/, args.join(" "));
      assert.doesNotMatch(run.stdout, /all passed/, "a partial run that checked nothing does not say it passed");
      assert.ok(run.unchanged, args.join(" "));
    }
    const named = verifyRun([fw, "--esx-set", join(dir, "none.json")]);
    assert.notEqual(named.status, 0, "a named set that is not there is an error, not a skip");
    assert.match(named.stderr, /none\.json/);
    assert.ok(named.unchanged);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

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
  const evaluate = (expr, ctx) => runInNewContext(expr.replace(/'/g, '"').replace(/\.cache-matched-key/g, '["cache-matched-key"]').replace(/ != /g, " !== ").replace(/ == /g, " === "), ctx);
  // the fork rule of verify, on the ESX-1's own answer; verify also waits for adopt, which a pull request skips
  assert.match(job("verify-esx"), /^    needs: ref\n/);
  assert.equal(`!cancelled() && needs.ref.result == 'success' && ${condition("verify-esx")}`,
    condition("verify").replace("needs.ref.outputs.run ==", "needs.ref.outputs.run_esx =="));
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
    // no earlier passed check of the same files is there (tools/ci/verify-key.mjs, tools/ci/pr-results.mjs)
    const known = { draft: { outputs: {} }, own: { outputs: {} }, paths: { outputs: {} }, marker: { outputs: {} }, passed: { outputs: {} }, pr: { outputs: {} } };
    const narrows = steps.filter(s => /\brun(_esx)?=false/.test(s) && evaluate(s.match(/(?:^|\n\s+)if: (.*)\n/)?.[1] ?? "true", { github, steps: known }));
    assert.deepEqual(narrows, [], `no step narrows a ${event_name}`);
    const ctx = { github, steps: known };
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
