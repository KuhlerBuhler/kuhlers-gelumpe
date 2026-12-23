import { test } from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { ALL, CASE_MODULES, TABLE, scope, scopeOf } from "../tools/ci/verify-scope.mjs";

const root = fileURLToPath(new URL("../", import.meta.url));
const read = f => readFileSync(`${root}${f}`, "utf8");

test("the case modules are the ones check.py runs and takes for --cases", () => {
  const check = read("tools/emu/check.py");
  const listed = check.match(/^CASE_MODULES = \(([^)]*)\)/m)[1].match(/"(\w+)"/g).map(s => s.slice(1, -1));
  assert.deepEqual([...listed].sort(), [...CASE_MODULES].sort());
  const imported = [...check.matchAll(/^from (\w+_cases) import .*\bhas_/gm)].map(m => m[1]);
  assert.deepEqual([...new Set(imported)].sort(), [...CASE_MODULES].sort());
});

test("every module in the table is a case module", () => {
  for (const [pattern, modules] of TABLE) {
    if (modules !== ALL) for (const m of modules) assert.ok(CASE_MODULES.includes(m), `${pattern}: ${m}`);
  }
});

// Every module in tools/emu by name, and what imports what at the top of a module. An edge can pass through a module
// that is no case module (shortcut_cases <- plugin_api33_cases, a group of remote_cases); that module adds its own scope.
const EMU = readdirSync(`${root}tools/emu`).filter(f => /^\w+\.py$/.test(f) && !f.startsWith("test_")).map(f => f.slice(0, -3));
const importers = m => EMU.filter(o => o !== m && new RegExp(`^(from ${m} import|import ${m}\\b)`, "m").test(read(`tools/emu/${o}.py`)));
const users = m => {
  const seen = new Set([m]);
  for (let todo = [m]; todo.length;) for (const o of importers(todo.pop())) if (!seen.has(o)) { seen.add(o); todo.push(o); }
  const out = new Set();
  for (const o of seen) {
    if (CASE_MODULES.includes(o)) out.add(o);
    else if (o !== m) { const s = scopeOf(`tools/emu/${o}.py`); if (s !== ALL) for (const c of s) out.add(c); }
  }
  return out;
};

test("a changed case module runs itself and every case module that imports from it", () => {
  for (const m of CASE_MODULES) {
    const s = scopeOf(`tools/emu/${m}.py`);
    if (s !== ALL) assert.deepEqual([...s].sort(), [...users(m)].sort(), m);
  }
});

test("a changed module of tools/emu with a row runs at least every case module that imports it", () => {
  for (const m of EMU.filter(m => !CASE_MODULES.includes(m))) {
    const s = scopeOf(`tools/emu/${m}.py`);
    if (s === ALL) continue;
    const missing = [...users(m)].filter(c => !s.includes(c));
    assert.deepEqual(missing, [], m);
  }
});

test("assembly and patch files map to the cases that test them", () => {
  assert.deepEqual(scope(["tools/patch/script_menu.s"]), ["cut_groups_cases", "dev_mode_cases", "ht_osc_cases", "init_pattern_cases", "last_pattern_cases", "menu_cases", "migrate_cases", "recording_cases", "sample_category_cases", "shortcut_cases", "stereo_pad_cases", "tube_cases"]);
  assert.deepEqual(scope(["tools/patch/script_sample_edit.s", "tools/patch/script_sample_edit_none.s"]), ["sample_category_cases", "swap_cases"]);
  assert.deepEqual(scope(["tools/patch/script_remote.s"]), ["remote_cases"]);
  assert.deepEqual(scope(["tools/patch/fx_card.s"]), ["fx_card_cases"]);
  assert.deepEqual(scope(["data/patches/dice.json", "data/patches/dice-synth.json"]), ["dice_cases"]);
  assert.deepEqual(scope(["tools/emu/remote_cases.py", "tools/emu/dice_cases.py"]), ["dice_cases", "remote_cases"]);
});

test("the shared core and any file not in the table mean all", () => {
  for (const f of ["tools/patch/script_vm.s", "tools/patch/script_hooks.s", "src/patch.mjs", "src/hooks.mjs",
    "tools/emu/machine.py", "tools/emu/bootmap.py", "tools/emu/check.py", "tools/emu/splash_cases.py",
    "data/patches/blech.json", "tools/patch/script_new.s", "tools/emu/lcd.py", "src/patcher.mjs",
    ".github/workflows/verify-patches.yml"]) {
    assert.equal(scopeOf(f), ALL, f);
    assert.equal(scope(["tools/patch/script_remote.s", f]), ALL, f);
  }
});

test("files the workflow does not run for add nothing, tests of the tools add nothing", () => {
  assert.deepEqual(scope(["docs/development.md", "test/dice.test.mjs", "data/patches/verified.json", "site/app/main.mjs"]), []);
  assert.deepEqual(scope(["tools/emu/test_lcd.py", "tools/patch/test_script_vm.py"]), []);
  assert.deepEqual(scope(["docs/development.md", "tools/patch/script_remote.s"]), ["remote_cases"]);
});

test("every emulator case file has a runner", () => {
  // research callers, run by hand only (their docstrings say so)
  const research = ["macro_cases", "project_cases", "sample_mmu_cases", "sample_pcm_cases", "sample_ram_cache_cases", "fx_level_cases"];
  const files = readdirSync(`${root}tools/emu`).filter(f => /^\w+_cases\.py$/.test(f) && !f.startsWith("test_")).map(f => f.slice(0, -3));
  const emu = readdirSync(`${root}tools/emu`).filter(f => f.endsWith(".py")).map(f => [f.slice(0, -3), read(`tools/emu/${f}`)]);
  const tests = readdirSync(`${root}test`).filter(f => f.endsWith(".mjs")).map(f => read(`test/${f}`)).join("\n");
  const runner = m => CASE_MODULES.includes(m)
    || emu.some(([o, src]) => o !== m && new RegExp(`^\\s*(from ${m} import|import ${m}\\b)|"${m}"`, "m").test(src))
    || tests.includes(`tools/emu/${m}.py"`);
  const orphans = files.filter(m => !research.includes(m) && !runner(m));
  assert.deepEqual(orphans, []);
});

test("native recording runs for its ARM and DSP sources and its card cases", () => {
  for (const path of ["tools/patch/recording_writer.s", "tools/patch/recording_reader.py", "tools/patch/recording_runtime.s", "tools/patch/recording_ui.s", "tools/patch/recording_dsp.py", "data/patches/native-recording-dsp.json", "tools/patch/recording_ui_synth.s", "tools/emu/recording_cases.py"]) {
    assert.deepEqual(scope([path]), ["recording_cases"], path);
  }
  for (const path of ["tools/patch/blue_resampling_dsp.s", "data/patches/blue-resampling-dsp-synth.json", "tools/patch/script_resample.s"]) {
    assert.deepEqual(scope([path]), ["blue_resampling_cases", "recording_cases"], path);
  }
});
