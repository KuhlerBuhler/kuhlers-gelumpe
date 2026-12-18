import { describe, test } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { mkdtempSync, readdirSync, readFileSync, rmSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { emuPython } from "./support/emu.mjs";
import { run as exec, slots } from "./support/spawn.mjs";

// The ESX-1 firmware in its emulator (tools/esx/emu): runs of isolated bootloader routines (runner.py) and a start
// from reset, with the user's own files (ESX_FW_DIR, the folder with the .BFS, .BSS and .BDS).
const local = process.env.E2_LOCAL_REQUIRED === "1" || process.env.E2_EMU_REQUIRED === "1" || process.env.ESX_EMU_REQUIRED === "1";
const folder = process.env.ESX_FW_DIR;
const runner = fileURLToPath(new URL("../tools/esx/emu/runner.py", import.meta.url));
const machine = fileURLToPath(new URL("../tools/esx/emu/machine.py", import.meta.url));
const checker = fileURLToPath(new URL("../tools/esx/emu/check.py", import.meta.url));
const core = fileURLToPath(new URL("../tools/esx/emu/sh3.c", import.meta.url));
const skip = !local ? "emulation only runs in test:local or test:emu" : !folder ? "ESX_FW_DIR not set" : false;

// With ESX_EMU_REQUIRED a missing folder is a failure, not a pass with nothing run.
if (process.env.ESX_EMU_REQUIRED === "1" && !folder) test("ESX_FW_DIR is set", () => assert.fail("ESX_FW_DIR is not set"));

const python = emuPython();
const sha256 = data => createHash("sha256").update(data).digest("hex");
const file = ext => join(folder, readdirSync(folder).find(name => name.toUpperCase().endsWith(ext)));
// The core's name hashes its source with LF line ends, as a checkout with CRLF has the same core.
const coreId = () => `sh3-${sha256(Buffer.from(readFileSync(core).toString("latin1").replace(/\r\n/g, "\n"), "latin1")).slice(0, 12)}`;

async function boot(args, env) {
  const result = await exec(python, [machine, "--fw-dir", folder, ...args], { timeout: 300_000, maxBuffer: 1024 * 1024, env });
  assert.ifError(result.error);
  assert.equal(result.status, 0, result.stderr || result.stdout);
  const lines = result.stdout.trim().split("\n");
  assert.equal(lines.length, 1, "one line of JSON");
  const report = JSON.parse(lines[0]);
  assert.equal(report.schema, 1);
  assert.equal(report.suite, "boot");
  assert.equal(report.hardware_contact, false);
  assert.equal(report.core, coreId());
  assert.equal(report.build, "esx");
  assert.equal(report.firmware_sha256, sha256(readFileSync(file(".BSS"))));
  assert.deepEqual(report.asserts, []);
  return report;
}

describe("the ESX-1 firmware in the emulator", { concurrency: slots }, () => {
  test("emulate:2026-11-29/esx-start, the ECC page read and the word sum of the bootloader on the core", { skip }, async () => {
    const result = await exec(python, [runner, "--fw-dir", folder], { timeout: 60_000, maxBuffer: 1024 * 1024 });
    assert.ifError(result.error);
    assert.equal(result.status, 0, result.stderr);
    const report = JSON.parse(result.stdout);
    assert.equal(report.schema, 1);
    assert.equal(report.suite, "ecc-and-word-sum");
    assert.equal(report.core, coreId());
    assert.equal(report.hardware_contact, false);
    assert.deepEqual(report.stubs, []);
    assert.equal(report.firmware_sha256, sha256(readFileSync(file(".BFS"))));
    // Korg's order of the three ECC bytes: the two line parity bytes swapped against ssfdc.ecc (the runner checks
    // that); the pages and the words are generated, so are the values.
    assert.deepEqual(report.cases.map(c => [c.name, c.ecc ?? [c.returned, c.stored]]), [
      ["ecc_page:zeros", "ffffff"],
      ["ecc_page:ones", "ffffff"],
      ["ecc_page:counting", "ffffff"],
      ["ecc_page:random-1", "a5a557"],
      ["ecc_page:random-2", "333303"],
      ["ecc_page:random-3", "c30c3f"],
      ["ecc_page:random-4", "3fc333"],
      ["ecc_page:random-5", "9a5997"],
      ["word_sum:empty", [1, "0x00000000"]],
      ["word_sum:outside", [1, "0x7d4300e0"]],
      ["word_sum:inside", [1, "0x49a53bd3"]],
      ["word_sum:misaligned", [0, null]],
      ["word_sum:misaligned-empty", [1, "0x00000000"]],
    ]);
  });

  test("emulator refuses a folder without firmware in German, without a traceback", { skip }, async () => {
    const result = await exec(python, [machine, "--fw-dir", join(folder, "no-such-folder")], { timeout: 60_000 });
    assert.ifError(result.error);
    assert.equal(result.status, 1);
    assert.equal(result.stdout, "");
    assert.match(result.stderr, /^Emulation failed: Kein Ordner mit der Firmware: /);
    assert.doesNotMatch(result.stderr, /Traceback/);
    // An empty name (an unset variable in --fw-dir "$ESX_FW_DIR") is no folder, not the current one.
    const empty = await exec(python, [machine, "--fw-dir", ""], { timeout: 60_000 });
    assert.ifError(empty.error);
    assert.equal(empty.status, 1);
    assert.match(empty.stderr, /^Emulation failed: Kein Ordner mit der Firmware angegeben\./);
  });

  test("emulate:2026-11-29/esx-start, from reset over the Recovery to the main screen", { skip }, async () => {
    const report = await boot(["--seconds", "3"]);
    assert.deepEqual(report.firmware, { bootloader: "1.01", os: "1.02", dsp: "1.02" });
    assert.equal(report.device_ms, 3000);
    assert.ok(report.booted_ms >= 2237 && report.booted_ms <= 2239, `main loop at ${report.booted_ms} ms`);
    assert.deepEqual(report.lines, ["--------", "A.01  "]);
    assert.ok(report.screens >= 3, `logo, Recovery and the main screen, saw ${report.screens} changes`);
    // INTEVT2 codes the interrupt controller lets through: TUNI0 0x400, the kernel tick; IRQ3 0x660, the DSP frame.
    assert.ok(report.interrupts.includes(0x400) && report.interrupts.includes(0x660), "kernel tick and DSP frame");
    assert.ok(report.nand_writes > 0, "the Recovery wrote the user area");
    assert.ok(report.dsp_words > 0, "the DSP program went to the host port");
    assert.ok(report.midi_out.length > 0 && report.midi_out.every(m => m === "f8"), "at rest only the MIDI clock");
    assert.deepEqual(report.unknown_bus, {});
  });

  test("emulate:2026-11-29/esx-start, a run from a kept start reports what a run from power-on reports", { skip }, async () => {
    // The start up to the first input comes from the boot cache (tools/esx/emu/bootcache.py), here in a temporary folder:
    // the first run makes it, the second takes it from the file, GELUMPE_CACHE=off starts at power-on.
    const dir = mkdtempSync(join(tmpdir(), "gelumpe-esx-cache-"));
    try {
      const args = ["--seconds", "3", "--midi", "C005@2.6"];
      const on = { ...process.env, GELUMPE_CACHE_DIR: dir, GELUMPE_CACHE: "" };
      const keptFiles = () => readdirSync(join(dir, "boot")).filter(name => !name.endsWith(".lock"));
      const made = await boot(args, on);
      assert.equal(keptFiles().length, 1, "the start was kept in a file");
      const kept = await boot(args, on);
      assert.equal(keptFiles().length, 1, "the second run took it from the file and made none of its own");
      const fresh = await boot(args, { ...process.env, GELUMPE_CACHE_DIR: dir, GELUMPE_CACHE: "off" });
      assert.deepEqual(kept, fresh);
      assert.deepEqual(made, fresh);
      assert.deepEqual(fresh.lines, ["--------", "A.06  "]);
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });

  test("emulate:2026-11-29/esx-start, program change from outside picks the pattern, MIDI before the start is dropped", { skip }, async () => {
    const report = await boot(["--seconds", "3", "--midi", "C005@1.0", "--midi", "C005@2.6"]);
    assert.equal(report.midi_dropped, 1);
    assert.deepEqual(report.lines, ["--------", "A.06  "]);
  });

  test("emulate:2026-12-02/esx-startphase, the OS as its own patched copy passes every check, with the progress and metrics lines of the Electribe 2", { skip }, async () => {
    // The task results go to a temporary folder, never the user's cache; the copy is the user's own .BSS, read where it is.
    const dir = mkdtempSync(join(tmpdir(), "gelumpe-esx-check-"));
    try {
      const bss = file(".BSS");
      const result = await exec(python, [checker, "--base", bss, "--patched", bss, "--fw-dir", folder],
        { timeout: 1_800_000, maxBuffer: 64 * 1024 * 1024, env: { ...process.env, GELUMPE_CACHE_DIR: dir, GELUMPE_CACHE: "" } });
      assert.ifError(result.error);
      assert.equal(result.status, 0, result.stderr.slice(-3000));
      const report = JSON.parse(result.stdout);
      assert.deepEqual(report.checks.filter(c => !c.ok), []);
      assert.equal(report.ok, true);
      assert.deepEqual(report.changed, []);
      const ids = report.checks.map(c => c.id);
      for (const id of ["header", "boot:normal", "dsp_boot_once", "start_phase", "dsp:start_reaches_the_dsp", "dsp:transfers_are_well_formed"]) {
        assert.ok(ids.includes(id), id);
      }
      assert.equal(ids.filter(id => id.startsWith("start_mode:")).length, 22, "every way of startmodes.py");
      const lines = result.stderr.split("\n").map(line => line.trim()).filter(line => line.startsWith("{")).map(line => JSON.parse(line));
      const last = lines.filter(line => line.progress).at(-1).progress;
      assert.equal(last.done, last.total);
      assert.deepEqual(last.groups.map(g => [g.id, g.name, g.state]), [["dsp_cases", "DSP-Schnittstelle", "done"], ["bootmap", "Start", "done"]]);
      assert.ok(lines.some(line => line.metrics?.kind === "pool"), "the metrics lines of check.py");
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });

  test("emulate:2026-11-29/esx-start, the NAND folder keeps All Init, and the next start runs from it without the Recovery", { skip }, async () => {
    // A temporary folder through GELUMPE_NAND_DIR, which --nand-dir without a folder takes; never the user's ~/.gelumpe.
    const dir = mkdtempSync(join(tmpdir(), "gelumpe-esx-nand-"));
    try {
      const env = { ...process.env, GELUMPE_NAND_DIR: dir };
      const init = await boot(["--nand-dir", "--seconds", "5.2", "--keys", "9,0+11,3@0", "--keys", "@0.3", "--keys", "9,2@0.5", "--keys", "@0.8"], env);
      assert.ok(init.nand_writes > 0, "All Init wrote the user area");
      assert.equal(statSync(join(dir, "esx.nand")).size, 69_206_016, "the raw NAND, 528 bytes a page");
      const next = await boot(["--nand-dir", "--seconds", "1"], env);
      assert.ok(next.booted_ms >= 739 && next.booted_ms <= 740, `main loop at ${next.booted_ms} ms`);
      assert.equal(next.nand_writes, 0, "no Recovery: nothing written");
      assert.deepEqual(next.lines, ["        ", "A.01  "]);
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });
});
