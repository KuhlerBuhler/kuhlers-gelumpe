import { describe, test } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync, rmSync, statSync } from "node:fs";
import { join } from "node:path";
import { startEsx as esx } from "./support/esx-service.mjs";
import { tempDir } from "./support/lifetime.mjs";
import { slots } from "./support/spawn.mjs";

// The ESX-1's service (tools/esx/emu/server.py) with the user's own firmware (ESX_FW_DIR, the folder with the .BFS,
// .BSS and .BDS), as test/emulator-session.test.mjs and emulator-flash.test.mjs drive the Electribe 2's: the three
// files and a start over HTTP, the display and the controls, the NAND file over a stop and a start. The service runs
// unthrottled, so the cases wait in device time (status.device_ms).
const local = process.env.E2_LOCAL_REQUIRED === "1" || process.env.E2_EMU_REQUIRED === "1" || process.env.ESX_EMU_REQUIRED === "1";
const folder = process.env.ESX_FW_DIR;
const skip = !local ? "emulation only runs in test:local or test:emu" : !folder ? "ESX_FW_DIR not set" : false;

// With ESX_EMU_REQUIRED a missing folder is a failure, not a pass with nothing run.
if (process.env.ESX_EMU_REQUIRED === "1" && !folder) test("ESX_FW_DIR is set", () => assert.fail("ESX_FW_DIR is not set"));

const NAND_BYTES = 69_206_016;
const sha256 = data => createHash("sha256").update(data).digest("hex");
const file = ext => join(folder, readdirSync(folder).find(name => name.toUpperCase().endsWith(ext)));
/** The upload of POST /firmware: the three files one after the other, read from the user's folder and kept nowhere. */
const firmware = () => Buffer.concat([".BFS", ".BSS", ".BDS"].map(ext => readFileSync(file(ext))));

describe("the ESX-1 service with the own firmware", { concurrency: slots }, () => {
  test("esx service: the three files boot to the main screen, and the controls go in", { skip }, async () => {
    const emu = await esx();
    try {
      let r = await emu.request("POST", "/firmware", firmware());
      assert.equal(r.status, 200, r.body.error);
      assert.equal(r.body.state, "loaded");
      assert.equal(r.body.firmware.build, "esx");
      assert.deepEqual(r.body.firmware.sha256, {
        bootloader: sha256(readFileSync(file(".BFS"))), os: sha256(readFileSync(file(".BSS"))), dsp: sha256(readFileSync(file(".BDS"))),
      });
      await emu.boot();
      // A new NAND: the Recovery first, the main loop at 2237.2 ms (docs/esx-emulator.md); the service looks every 20 ms.
      assert.ok(emu.seen.booted_ms >= 2200 && emu.seen.booted_ms <= 2260, `main loop seen at ${emu.seen.booted_ms} ms`);
      await emu.until("the main screen", () => emu.lines()?.[1] === "A.01  ");
      assert.deepEqual(emu.lines(), ["--------", "A.01  "]);
      assert.equal(emu.seen.displays.at(-1).length, 8 + 6 + 64, "both lines, then the CGRAM");
      assert.ok(emu.seen.displays.some(d => d.subarray(0, 8).toString("latin1") === "Recovery"), "the Recovery was shown");
      assert.ok(Object.keys(emu.seen.leds.at(-1)).length > 0, "LEDs are lit on the main screen");

      await emu.press(11, 4);                                         // GLOBAL
      await emu.until("the Global menu", () => emu.lines()?.[0] === "Metronom");
      await emu.until("the GLOBAL LED", () => emu.seen.leds.at(-1)["2"] === 255);   // row 0, bit 2
      assert.equal((await emu.request("POST", "/input", JSON.stringify({ kind: "encoder", index: 0, delta: 1 }))).status, 200);
      await emu.until("the dial's next value", () => emu.lines()?.[1] === "Rec0  ");
      await emu.press(9, 5);                                          // PATTERN, back
      await emu.until("the main screen again", () => emu.lines()?.[1] === "A.01  ");
      assert.equal((await emu.request("POST", "/input", JSON.stringify({ kind: "knob", index: 3, value: 100 }))).status, 200);
      await emu.until("the knob's parameter", () => emu.lines()?.[0] === "Cutoff  ");   // group 0, channel 3
      assert.equal((await emu.request("POST", "/input", JSON.stringify({ kind: "effect", value: 1 }))).status, 200);
      await emu.until("the Effect switch's type", () => emu.lines()?.[0] === "BPMDelay");

      for (const [cmd, error] of [
        [{ kind: "button", row: 16, column: 0, down: true }, "button: row muss zwischen 0 und 15 liegen."],
        [{ kind: "knob", index: 14, value: 0 }, "knob: index muss zwischen 0 und 13 liegen."],
        [{ kind: "knob", index: 0, value: 1024 }, "knob: value muss zwischen 0 und 1023 liegen."],
        [{ kind: "encoder", index: 0, delta: 17 }, "encoder: delta muss zwischen -16 und 16 liegen."],
        [{ kind: "effect", value: 16 }, "effect: value muss zwischen 0 und 15 liegen."],
      ]) {
        r = await emu.request("POST", "/input", JSON.stringify(cmd));
        assert.deepEqual([r.status, r.body.error], [400, error], JSON.stringify(cmd));
      }
      assert.equal(emu.status.state, "running");
    } finally {
      await emu.close();
    }
  });

  test("esx service: the NAND file outlives a stop, and the next start boots from it", { skip }, async () => {
    const emu = await esx();
    const nand = join(emu.cards, "nand", "esx.nand");
    try {
      assert.equal((await emu.request("POST", "/firmware", firmware())).status, 200);
      const run = async () => {
        await emu.boot();
        await emu.settle(100);
        assert.equal((await emu.request("POST", "/stop", "{}")).body.state, "stopped");
        assert.equal(statSync(nand).size, NAND_BYTES);
        return sha256(readFileSync(nand));
      };
      const first = await run();                                       // a new NAND, its Recovery, written to the file
      const second = await run();                                      // from the file: the Recovery writes on top of it
      assert.notEqual(second, first, "the second start booted from the saved NAND, not from a new one");
      rmSync(nand);
      assert.equal(await run(), first, "a new NAND again: the emulator writes the same bytes, the main screen none");
    } finally {
      await emu.close();
    }
    assert.equal(existsSync(emu.cards), false, "the service took its folders along");
  });

  test("esx service: without a C compiler it runs, and starting the ESX-1 says what is missing", { skip }, async () => {
    // CC is part of the library's name (native.py), so no library built before is taken.
    const emu = await esx({ CC: join(tempDir("esx-no-cc-"), "cc") });
    try {
      assert.equal((await emu.request("POST", "/firmware", firmware())).status, 200);
      const r = await emu.request("POST", "/start", "{}");
      assert.equal(r.status, 500);
      assert.match(r.body.error, /SH-3-Kern lässt sich nicht bauen: einen C-Compiler installieren oder CC setzen/);
      const status = (await emu.request("GET", "/status")).body;
      assert.deepEqual([status.state, status.error], ["loaded", r.body.error]);
    } finally {
      await emu.close();
    }
  });
});
