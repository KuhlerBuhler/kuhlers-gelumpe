import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { emuPython } from "./support/emu.mjs";
import { run as exec } from "./support/spawn.mjs";

// A copy that cannot start must give a red report, not a check that stops with an error: the app shows the first as
// "nicht bestanden" and the second as "Emulator konnte nicht starten". One process, as in the Android app.
const local = process.env.E2_LOCAL_REQUIRED === "1" || process.env.E2_EMU_REQUIRED === "1";
const vsb = process.env.E2_VSB;
const skip = !local ? "emulation only runs in test:local or test:emu" : !vsb ? "E2_VSB not set" : false;
const checker = fileURLToPath(new URL("../tools/emu/check.py", import.meta.url));
const ENTRY = 0x170;             // the first instruction the CPU runs, RAM 0xC0000070

for (const [name, word] of [["an endless loop", 0xeafffffe], ["an instruction the CPU does not know", 0xe7f000f0]]) {
  test(`check: ${name} at the entry is a failed result`, { skip, timeout: 10 * 60_000 }, async () => {
    const dir = mkdtempSync(join(tmpdir(), "gelumpe-check-broken-"));
    try {
      const copy = Buffer.from(readFileSync(vsb)), patched = join(dir, "SYSTEM.VSB");
      copy.writeUInt32LE(word, ENTRY);
      writeFileSync(patched, copy);
      const run = await exec(emuPython(), [checker, "--base", vsb, "--patched", patched, "--quick"],
        { timeout: 9 * 60_000, maxBuffer: 16 * 1024 * 1024, env: { ...process.env, GELUMPE_JOBS: "1", GELUMPE_CACHE: "off" } });
      assert.ifError(run.error);
      const report = JSON.parse(run.stdout);
      assert.equal(report.ok, false);
      const failed = report.checks.filter(c => !c.ok).map(c => c.id);
      assert.ok(failed.includes("boot:normal") && failed.includes("kill_switch"), failed.join(" "));
      assert.equal(failed.includes("boot_crashed"), word !== 0xeafffffe, failed.join(" "));
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });
}
