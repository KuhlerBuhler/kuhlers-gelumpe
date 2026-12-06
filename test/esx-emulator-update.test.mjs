import { describe, test } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { applyPatches, PATCH_FORMAT, toHex } from "../src/patch.mjs";
import { FREE_RUNS, IMAGE } from "../data/patch-ram-esx.mjs";
import { emuPython } from "./support/emu.mjs";
import { startEsx } from "./support/esx-service.mjs";
import { run as exec } from "./support/spawn.mjs";

// The update trial of the ESX-1, end to end in its service, as test/emulator-update.test.mjs is the Electribe 2's: the
// user's own files run, a patched copy of the .BSS lies in the card root as SYSTEM.BSS, ND VerUp (PATTERN + StepEdit
// held at power on) writes it into the internal NAND, and the restart runs it. Then the original the same way back.
// Needs the user's own firmware (ESX_FW_DIR); the copy is made here, in memory, and the service keeps its card and its
// NAND in a temporary folder it takes along.
const local = process.env.E2_LOCAL_REQUIRED === "1" || process.env.E2_EMU_REQUIRED === "1" || process.env.ESX_EMU_REQUIRED === "1";
const folder = process.env.ESX_FW_DIR;
const skip = !local ? "emulation only runs in test:local or test:emu" : !folder ? "ESX_FW_DIR not set" : false;

// With ESX_EMU_REQUIRED a missing folder is a failure, not a pass with nothing run.
if (process.env.ESX_EMU_REQUIRED === "1" && !folder) test("ESX_FW_DIR is set", () => assert.fail("ESX_FW_DIR is not set"));

const ND_VERUP = [[9, 5], [10, 5]];                     // PATTERN + StepEdit (tools/esx/emu/startmodes.py)
const sha = bytes => createHash("sha256").update(bytes).digest("hex");
const file = ext => join(folder, readdirSync(folder).find(name => name.toUpperCase().endsWith(ext)));
const python = emuPython();
const emuDir = fileURLToPath(new URL("../tools/esx/emu/", import.meta.url));

/** The SHA-256 of the OS in a NAND file, as a .BSS: the NAND holds the content first and the head behind it. */
async function nandOs(nand) {
  const read = "import hashlib, sys; sys.path.insert(0, sys.argv[1]); import ssfdc; "
    + "d = ssfdc.Image.load(open(sys.argv[2], 'rb').read()).read(0, 0x1000); print(hashlib.sha256(d[-32:] + d[:-32]).hexdigest())";
  const result = await exec(python, ["-c", read, emuDir, nand], { timeout: 120_000 });
  assert.ifError(result.error);
  assert.equal(result.status, 0, result.stderr);
  return result.stdout.trim();
}

describe("the update trial of the ESX-1", () => {
  test("esx update: ND VerUp writes the patched .BSS from the card into the NAND, the restart runs it, and the original goes back the same way", { skip }, async () => {
    const original = new Uint8Array(readFileSync(file(".BSS")));
    // One raw change in the free room behind the kernel's pool (data/patch-ram-esx.mjs), its bytes the original's
    // inverted; applyPatches balances the word sum in the last word.
    const at = FREE_RUNS[0].start - IMAGE.start + 0x20;
    const change = { file: at, bytes: toHex(original.subarray(at, at + 4).map(b => b ^ 0xff)), expect: sha(original.subarray(at, at + 4)) };
    const res = await applyPatches(original, [{ format: PATCH_FORMAT, version: 1, id: "esx-update-trial", builds: ["esx"], changes: [change] }]);
    assert.equal(res.ok, true, res.reasons.join(" "));
    const copy = res.bytes;
    assert.notEqual(sha(copy), sha(original));

    const emu = await startEsx();
    const nand = join(emu.cards, "nand", "esx.nand");
    try {
      const upload = Buffer.concat([readFileSync(file(".BFS")), original, readFileSync(file(".BDS"))]);
      assert.equal((await emu.request("POST", "/firmware", upload)).status, 200);
      /** What the page's trial does: the file on the card, then the start with PATTERN + StepEdit held, off and on. */
      const update = async (bss, kept) => {
        const put = await emu.request("POST", "/sd/system", bss);
        assert.equal(put.status, 200, put.body.error);
        assert.deepEqual([put.body.inserted, put.body.system], [true, "SYSTEM.BSS"]);
        assert.deepEqual(readFileSync(join(emu.cards, "card", "SYSTEM.BSS")), Buffer.from(bss));
        assert.equal(existsSync(join(emu.cards, "card", "vorher", "SYSTEM-vorher.BSS")), kept !== null);
        if (kept) assert.deepEqual(readFileSync(join(emu.cards, "card", "vorher", "SYSTEM-vorher.BSS")), Buffer.from(kept));
        const shown = emu.seen.displays.length;
        const start = await emu.request("POST", "/start", JSON.stringify({ held: ND_VERUP }));
        assert.equal(start.status, 200, start.body.error);
        await emu.until("the end of the update", () => emu.lines()?.join("|") === "Turn OFF|Please");
        const texts = emu.seen.displays.slice(shown).map(d => d.subarray(0, 14).toString("latin1"));
        assert.ok(texts.includes("CompleteUpDate"), "Complete UpDate, then Turn OFF Please (docs/messungen/2026-11-29-esx-start.md)");
        assert.equal((await emu.request("POST", "/input", JSON.stringify({ kind: "power", down: true }))).status, 200);
        await emu.until("the device to switch off", () => emu.status.state === "off");
        // The NAND file is written once the run has ended; /stop waits for that, and the device stays off.
        assert.equal((await emu.request("POST", "/stop", "{}")).body.state, "off");
        assert.equal(await nandOs(nand), sha(bss), "the NAND holds the file from the card");
        [emu.seen.booted_ms, emu.seen.starting] = [null, false];
        assert.equal((await emu.request("POST", "/input", JSON.stringify({ kind: "power", down: true }))).status, 200);
        await emu.until("the restart", () => emu.seen.booted_ms !== null);
        await emu.until("the main screen", () => /^A\.\d\d/.test(emu.lines()?.[1] ?? ""));
        assert.equal(emu.status.firmware.sha256.os, sha(bss), "after the restart the file from the card runs");
        assert.equal(emu.status.error, null);
      };
      await update(copy, null);
      await update(original, copy);
      assert.equal((await emu.request("POST", "/stop", "{}")).status, 200);
      assert.equal(await nandOs(nand), sha(original), "the NAND holds the original again");
    } finally {
      await emu.close();
    }
    assert.equal(existsSync(emu.cards), false, "the service took its folders along, the copy with them");
  });
});
