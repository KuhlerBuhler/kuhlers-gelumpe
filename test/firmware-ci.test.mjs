import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { runInNewContext } from "node:vm";
import { DSP_CASES, ESX_FIRMWARE, firmwareMatrix } from "../tools/ci/firmware-matrix.mjs";
import { CASE_MODULES, scopeOf, workflowPaths } from "../tools/ci/verify-scope.mjs";

const root = fileURLToPath(new URL("../", import.meta.url));
const read = path => readFileSync(`${root}${path}`, "utf8");
// with LF line ends, also in a checkout with CRLF
const lf = path => read(path).replace(/\r\n/g, "\n");

test("only feature PRs into develop or release branches select cached case checks", () => {
  const workflow = read(".github/workflows/verify-patches.yml");
  const [, condition, body] = workflow.match(/- id: scope\n\s+if: ([^\n]+)\n([\s\S]*?)(?=\n      -)/);
  for (const [event_name, base_ref, expected] of [
    ["pull_request", "develop", true],
    ["pull_request", "release/1.4.5", true],
    ["pull_request", "release/2.0.0", true],
    ["pull_request", "main", false],
    ["pull_request", "release-candidate", false],
    ["pull_request", "feature/release/1.4.5", false],
    ["pull_request", "other", false],
    ["push", "release/1.4.5", false],
    ["workflow_dispatch", "release/1.4.5", false],
  ]) {
    assert.equal(runInNewContext(condition, {
      github: { event_name, base_ref },
      startsWith: (value, prefix) => value.toLowerCase().startsWith(prefix.toLowerCase()),
    }), expected, `${event_name} into ${base_ref}`);
  }
  assert.match(body, /node tools\/ci\/verify-scope\.mjs/);
  assert.match(body, /echo "full=false"/);
  assert.match(body, /echo "cases=\$cases"/);
  assert.match(workflow, /full: \$\{\{ steps\.scope\.outputs\.full \|\| steps\.push\.outputs\.full \|\| 'true' \}\}/);
  assert.match(workflow, /full: \$\{\{ needs\.ref\.outputs\.full == 'true' \}\}/);
  assert.match(read(".github/workflows/release.yml"), /full: true/);
  const shared = read(".github/workflows/firmware-check.yml");
  assert.match(shared, /task-cache:\n\s+needs: plan\n\s+if: \$\{\{ !cancelled\(\) && needs\.plan\.result == 'success' && !inputs\.full \}\}/);
  assert.match(shared, /name: Develop task results\n\s+uses: actions\/cache\/restore@v6/);
  assert.match(shared, /name: Task results of this run\n\s+if: \$\{\{ !inputs\.full \}\}\n\s+uses: actions\/download-artifact@v8/);
});

test("three firmwares are sharded, Hacktribe for the blue runs one start check", () => {
  const { firmwares, parts, smokes } = firmwareMatrix(4);
  assert.deepEqual(parts, [1, 2, 3, 4]);
  assert.deepEqual(firmwares.map(f => f.name), ["hacktribe", "red", "blue"]);
  for (const f of firmwares) {
    assert.match(f.sha256, /^[a-f0-9]{64}$/);
    assert.match(f.secret, /^E2_VSB_(?:URL|STOCK_URL|SYNTH_URL)$/);
  }
  const blue = smokes.filter(f => f.name === "hacktribe-blue");
  assert.deepEqual(blue.map(f => f.kind), ["quick"]);
  assert.equal(blue[0].secret, firmwares[0].secret);
  assert.match(blue[0].blue_head, /^[a-f0-9]{64}$/);
  assert.deepEqual(firmwareMatrix(2).parts, [1, 2]);
  for (const n of [0, -1, 1.5, 65, "4", undefined]) assert.throws(() => firmwareMatrix(n));
});

test("a rerun with fewer parts selects only its own count and hardware artifacts", () => {
  const four = firmwareMatrix(4), two = firmwareMatrix(2);
  const artifactNames = matrix => matrix.firmwares.flatMap(f => matrix.parts.map(i => `${f.artifact}-${i}`));
  const stored = [...artifactNames(four), ...artifactNames(two)];
  for (const f of two.firmwares) {
    const selected = stored.filter(name => name.startsWith(`${f.artifact}-`));
    assert.deepEqual(selected, [1, 2].map(i => `${f.artifact}-${i}`));
    assert.match(f.artifact, new RegExp(`^firmware-shard-${f.name}--2$`));
  }
});

test("start and editor checks occupy independent jobs with the original hardware and case coverage", () => {
  const kinds = options => firmwareMatrix(4, options).smokes.map(f => [f.name, f.kind]);
  const starts = [["hacktribe", "start"], ["red", "start"], ["blue", "start"], ["hacktribe-blue", "quick"]];
  const editor = [["hacktribe", "editor"], ["red", "editor"], ["blue", "editor"]];
  const chain = [["hacktribe", "boot-chain"], ["red", "boot-chain"]];
  const full = [...starts, ...editor, ...chain];
  assert.deepEqual(kinds(), full);
  assert.deepEqual(kinds({ full: false, cases: "" }), starts);
  assert.deepEqual(kinds({ full: false, cases: "remote_cases,menu_cases" }), starts);
  assert.deepEqual(kinds({ full: false, cases: "remote_cases,fx_card_cases" }), [...starts, ...editor]);
  assert.deepEqual(kinds({ full: false, cases: "boot_menu_cases,menu_cases" }), [...starts, ...chain]);
  assert.deepEqual(kinds({ full: false, cases: "all" }), full);
  assert.deepEqual(kinds({ full: true, cases: "" }), full);
  assert.deepEqual(kinds({ full: false, cases: "not_fx_card_cases" }), starts);
});

test("the boot chain jobs load the blue original next to their own", () => {
  const { firmwares, smokes } = firmwareMatrix(4);
  const blue = firmwares.find(f => f.name === "blue");
  for (const f of smokes) {
    const chain = f.kind === "boot-chain";
    assert.equal(f.blue_secret, chain ? blue.secret : undefined, `${f.kind} ${f.name}`);
    assert.equal(f.blue_sha256, chain ? blue.sha256 : undefined, `${f.kind} ${f.name}`);
  }
});

test("shared verification sources are part of the firmware scope", () => {
  const runs = workflowPaths();
  for (const path of [".github/workflows/firmware-check.yml", ".github/actions/firmware-input/action.yml", "tools/ci/firmware-matrix.mjs",
    ".github/workflows/esx-firmware-check.yml", ".github/actions/esx-firmware-input/action.yml"]) assert.ok(runs(path), path);
});

test("every firmware job uses the same pinned hosted runner", () => {
  for (const file of ["firmware-check.yml", "esx-firmware-check.yml"]) {
    const jobs = lf(`.github/workflows/${file}`).split("\njobs:\n")[1];
    const jobNames = [...jobs.matchAll(/^  ([a-z-]+):$/gm)].map(m => m[1]);
    const runners = [...jobs.matchAll(/^    runs-on: (.+)$/gm)].map(m => m[1]);
    assert.ok(jobNames.length > 0, file);
    assert.equal(runners.length, jobNames.length, file);
    assert.deepEqual([...new Set(runners)], ["ubuntu-24.04-arm"], file);
  }
});

test("the shared environment pins Python and reports its complete build identity", () => {
  const setup = read(".github/actions/firmware-input/action.yml");
  assert.match(setup, /python-version: "3\.12\.16"/);
  assert.match(setup, /tools\/emu\/\.venv\/bin\/python -c "import sys; print\(sys\.version\)"/);
  // the ESX-1's environment is the same: Node, Python, the venv
  const steps = text => text.split("\n  steps:\n")[1].split(/\n    (?:#|- name:)/)[0];
  assert.equal(steps(lf(".github/actions/esx-firmware-input/action.yml")), steps(lf(".github/actions/firmware-input/action.yml")));
});

test("the ESX-1's three files come from their secrets into an empty folder, each checked against its fingerprint", () => {
  const action = lf(".github/actions/esx-firmware-input/action.yml");
  const load = action.split("- name: Fingerprinted firmware input\n")[1];
  assert.match(load, /rm -rf "\$RUNNER_TEMP\/esx"\n\s+mkdir "\$RUNNER_TEMP\/esx"\n\s+for kind in BFS BSS BDS; do/);
  // the line of firmware-input for a secret that is not set
  assert.match(read(".github/actions/firmware-input/action.yml"), /echo "::error::firmware download secret is not set"/);
  assert.match(load, /\[ -n "\$\{!url\}" \] \|\| \{ echo "::error::firmware download secret is not set \(ESX_\$url\)"; exit 1; \}/);
  assert.match(load, /curl -fsSL "\$\{!url\}" -o "\$RUNNER_TEMP\/esx\/ESX\.\$kind"\n\s+echo "\$\{!sha256\}  \$RUNNER_TEMP\/esx\/ESX\.\$kind" \| sha256sum -c/);
  for (const kind of ["bfs", "bss", "bds"]) {
    const KIND = kind.toUpperCase();
    assert.match(load, new RegExp(`${KIND}_URL: \\$\\{\\{ inputs\\.${kind}-url \\}\\}\\n\\s+${KIND}_SHA256: \\$\\{\\{ inputs\\.${kind}-sha256 \\}\\}`));
  }
});

test("the ESX-1's entry holds the secret and the fingerprint of each of its three files", () => {
  assert.deepEqual(Object.keys(ESX_FIRMWARE), ["bfs", "bss", "bds"]);
  for (const kind of ["bfs", "bss", "bds"]) {
    assert.match(ESX_FIRMWARE[kind].sha256, /^[a-f0-9]{64}$/, kind);
    assert.equal(ESX_FIRMWARE[kind].secret, `ESX_${kind.toUpperCase()}_URL`);
  }
  assert.equal(new Set(["bfs", "bss", "bds"].map(kind => ESX_FIRMWARE[kind].sha256)).size, 3);
  assert.ok(!firmwareMatrix(4).firmwares.some(f => f.name === "esx" || f.secret.startsWith("ESX_")));
  // what the plan job of esx-firmware-check.yml writes to its outputs
  const out = spawnSync(process.execPath, ["tools/ci/firmware-matrix.mjs", "esx"], { cwd: root, encoding: "utf8" });
  assert.equal(out.status, 0, out.stderr);
  assert.equal(out.stdout.trim(), `firmware=${JSON.stringify(ESX_FIRMWARE)}`);
});

test("the ESX-1's check runs its tests and its check before the export on its own files, and keeps nothing of them", () => {
  const esx = lf(".github/workflows/esx-firmware-check.yml");
  const job = name => esx.match(new RegExp(`\\n  ${name}:\\n([\\s\\S]*?)(?=\\n  [a-z-]+:\\n|$)`))[1];
  assert.match(esx, /\non:\n  workflow_call:\n    inputs:\n      ref:\n/);
  assert.doesNotMatch(esx, /^  (?:push|pull_request|pull_request_target|workflow_dispatch|schedule):/m);
  for (const kind of ["bfs", "bss", "bds"]) {
    assert.match(esx, new RegExp(`\\n      ${ESX_FIRMWARE[kind].secret}:\\n        required: false\\n`));
    // each job's download: the secret the plan's entry names, with the fingerprint of the same file, as
    // firmware-check.yml takes secrets[matrix.firmware.secret]
    const pairs = esx.match(new RegExp(`${kind}-url: \\$\\{\\{ secrets\\[fromJSON\\(needs\\.plan\\.outputs\\.firmware\\)\\.${kind}\\.secret\\] \\}\\}\\n\\s+${kind}-sha256: \\$\\{\\{ fromJSON\\(needs\\.plan\\.outputs\\.firmware\\)\\.${kind}\\.sha256 \\}\\}`, "g"));
    assert.equal(pairs?.length, 2, kind);
  }
  assert.doesNotMatch(esx.split("\njobs:\n")[1], /secrets\.ESX_/);
  assert.match(esx, /GELUMPE_JOBS: "4"/);
  assert.match(job("plan"), /run: node tools\/ci\/firmware-matrix\.mjs esx >> "\$GITHUB_OUTPUT"/);
  assert.match(job("check"), /run: tools\/emu\/\.venv\/bin\/python tools\/esx\/emu\/check\.py --base "\$RUNNER_TEMP\/esx\/ESX\.BSS" --patched "\$RUNNER_TEMP\/esx\/ESX\.BSS" --fw-dir "\$RUNNER_TEMP\/esx"/);
  assert.match(job("smoke"), /ESX_EMU_REQUIRED: "1"\n\s+ESX_FW_DIR: \$\{\{ runner\.temp \}\}\/esx\n\s+run: node --test test\/esx-emu\.test\.mjs test\/esx-emulator\.test\.mjs test\/esx-emulator-service\.test\.mjs/);
  assert.match(job("complete"), /needs: \[check, smoke\]\n\s+if: \$\{\{ !cancelled\(\) \}\}/);
  assert.match(job("complete"), /run: '\[ "\$CHECK" = success \] && \[ "\$SMOKE" = success \]'/);
  assert.doesNotMatch(esx, /^\s+concurrency:/m);
  assert.doesNotMatch(esx, /upload-artifact|actions\/cache|path:/);
  for (const caller of ["verify-patches.yml", "release.yml", "fork-check.yml"]) {
    assert.match(lf(`.github/workflows/${caller}`), /\n  verify-esx:\n[\s\S]*?uses: \.\/\.github\/workflows\/esx-firmware-check\.yml/, caller);
  }
  assert.match(read(".github/workflows/release.yml"), /needs: \[due, build, android, verify, verify-esx, verified-pairs\]/);
});

test("PR and publication use one shared firmware execution with mandatory joins and smoke tests", () => {
  const shared = read(".github/workflows/firmware-check.yml");
  for (const caller of ["verify-patches.yml", "release.yml"]) assert.match(read(`.github/workflows/${caller}`), /uses: \.\/\.github\/workflows\/firmware-check\.yml/);
  assert.match(shared, /--shard/);
  assert.match(shared, /--join-shards/);
  assert.match(shared, /test\/emulator-fxcard\.test\.mjs/);
  assert.match(shared, /test\/emulator-start-phase\.test\.mjs/);
  assert.match(shared, /needs: \[plan, shard\]/);
  assert.match(shared, /needs: \[join, smoke\]/);
  assert.match(shared, /GELUMPE_JOBS: "4"/);
  assert.match(shared, /if: matrix\.firmware\.kind == 'editor'/);
  assert.match(shared, /if: matrix\.firmware\.kind == 'start'/);
  assert.match(shared, /if: matrix\.firmware\.kind == 'quick'/);
  assert.match(shared, /if: matrix\.firmware\.kind == 'boot-chain'/);
  assert.match(shared, /test\/emulator-boot-chain\.test\.mjs/);
  assert.match(shared, /name: \$\{\{ matrix\.firmware\.artifact \}\}-\$\{\{ matrix\.part \}\}/);
  assert.match(shared, /pattern: \$\{\{ matrix\.firmware\.artifact \}\}-\*/);
  assert.doesNotMatch(shared, /^\s+concurrency:/m);
  assert.equal([...shared.matchAll(/GELUMPE_NODE_RESULTS: \$\{\{ !inputs\.full && 'strict' \|\| '' \}\}/g)].length, 2);
  assert.doesNotMatch(shared, /path:.*(?:SYSTEM\.VSB|\/boot|\/power-on)/);
});

test("the shard join still runs when the optional DSP worker is skipped", () => {
  const workflow = read(".github/workflows/firmware-check.yml");
  const join = workflow.match(/\n  join:\n([\s\S]*?)\n  [a-z-]+:\n/)[1];
  assert.match(join, /if: \$\{\{ !cancelled\(\) && needs\.shard\.result == 'success' \}\}/);
});

test("a firmware gets the Blackfin worker when one of its DSP cases is selected", () => {
  const dsp = options => { const m = firmwareMatrix(8, options); return [m.dsp, ...m.firmwares.filter(f => f.dsp).map(f => f.name)]; };
  const all = [true, "hacktribe", "red", "blue"];
  assert.deepEqual(dsp(), all);
  assert.deepEqual(dsp({ full: true, cases: "" }), all);
  assert.deepEqual(dsp({ full: false, cases: "all" }), all);
  assert.deepEqual(dsp({ full: false, cases: "native_ifx_quiet_cases" }), all);
  assert.deepEqual(dsp({ full: false, cases: "blue_resampling_cases,user_samples_cases" }), [true, "blue"]);
  assert.deepEqual(dsp({ full: false, cases: "blackfin_swap_cases" }), [true, "hacktribe", "red"]);
  assert.deepEqual(dsp({ full: false, cases: "menu_cases,paint_osc_dsp_cases" }), [true, "hacktribe", "red"]);
  assert.deepEqual(dsp({ full: false, cases: "tube_cases" }), [true]);   // the job dsp-tube, no shard
  assert.deepEqual(dsp({ full: false, cases: "menu_cases" }), [false]);
  assert.deepEqual(dsp({ full: false, cases: "" }), [false]);
  assert.ok(firmwareMatrix(8).smokes.filter(f => f.name === "hacktribe-blue").every(f => !f.dsp));
});

test("every case module that needs the Blackfin worker is listed, and a change to the worker runs it", () => {
  const listed = [...new Set(Object.values(DSP_CASES).flat())].sort();
  const need = readdirSync(`${root}tools/emu`).filter(f => /_cases\.py$/.test(f)).map(f => f.slice(0, -3))
    .filter(m => CASE_MODULES.includes(m) && read(`tools/emu/${m}.py`).includes("GELUMPE_DSP_REQUIRED")).sort();
  assert.deepEqual(listed, need);
  for (const f of ["tools/dsp/build_qemu.py", ".github/actions/dsp-worker/action.yml"]) assert.deepEqual([...scopeOf(f)].sort(), listed, f);
});

test("the shards and the join always plan the DSP cases, the worker comes from the matrix", () => {
  const shared = lf(".github/workflows/firmware-check.yml");
  const job = name => shared.match(new RegExp(`\\n  ${name}:\\n([\\s\\S]*?)(?=\\n  [a-z-]+:\\n|$)`))[1];
  assert.match(job("plan"), /dsp: \$\{\{ steps\.matrix\.outputs\.dsp \}\}/);
  assert.match(job("dsp-worker"), /needs: plan\n\s+if: needs\.plan\.outputs\.dsp == 'true'\n/);
  assert.match(job("shard"), /- id: dsp\n\s+if: matrix\.firmware\.dsp\n\s+uses: \.\/\.github\/actions\/dsp-worker\n/);
  for (const name of ["shard", "join"]) assert.match(job(name), /\n\s+GELUMPE_DSP_REQUIRED: "1"\n/, name);
  assert.equal([...shared.matchAll(/GELUMPE_DSP_REQUIRED:/g)].length, 2);
  const out = spawnSync(process.execPath, ["tools/ci/firmware-matrix.mjs", "8", "false", "blue_resampling_cases"], { cwd: root, encoding: "utf8" });
  assert.equal(out.status, 0, out.stderr);
  assert.match(out.stdout, /^dsp=true$/m);
});
