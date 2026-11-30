import { describe, test } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync, rmSync, statSync } from "node:fs";
import { join } from "node:path";
import { startService } from "./support/emu.mjs";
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

const ORIGIN = "http://127.0.0.1:8737";
const NAND_BYTES = 69_206_016;
const sha256 = data => createHash("sha256").update(data).digest("hex");
const file = ext => join(folder, readdirSync(folder).find(name => name.toUpperCase().endsWith(ext)));
/** The upload of POST /firmware: the three files one after the other, read from the user's folder and kept nowhere. */
const firmware = () => Buffer.concat([".BFS", ".BSS", ".BDS"].map(ext => readFileSync(file(ext))));
const poll = ms => new Promise(r => setTimeout(r, ms));

/** The service of the ESX-1 in temporary folders (its SmartMedia folder, its NAND in there, the boot cache), with a client. */
async function esx(env = {}) {
  const service = await startService({ device: "esx", env: { GELUMPE_CACHE_DIR: tempDir("esx-cache-"), ...env } });
  const base = `http://127.0.0.1:${service.port}`;
  const headers = { "X-Emu-Token": service.token, Origin: ORIGIN };
  const request = async (method, path, body) => {
    const res = await fetch(base + path, { method, body, headers, signal: AbortSignal.timeout(60_000) });
    return { status: res.status, body: await res.json() };
  };
  const status = { device_ms: 0, state: "empty", booted: false };
  const seen = { displays: [], leds: [], booted_ms: null, starting: false };
  const events = new AbortController();
  const stream = await fetch(`${base}/events?token=${service.token}`, { headers: { Origin: ORIGIN }, signal: events.signal });
  (async () => {
    const decoder = new TextDecoder();
    let buffer = "";
    try {
      for await (const chunk of stream.body) {
        buffer += decoder.decode(chunk, { stream: true });
        let end;
        while ((end = buffer.indexOf("\n\n")) >= 0) {
          const block = buffer.slice(0, end);
          buffer = buffer.slice(end + 2);
          const kind = block.match(/^event: (.*)$/m)?.[1];
          const data = block.match(/^data: (.*)$/m)?.[1];
          if (kind === "status") {
            Object.assign(status, JSON.parse(data));
            // A start is running and not booted, then booted: the device time of that, from this start and no earlier one.
            if (status.state === "running" && !status.booted) seen.starting = true;
            if (status.state === "running" && status.booted && seen.starting) [seen.booted_ms, seen.starting] = [status.device_ms, false];
          }
          if (kind === "display") seen.displays.push(Buffer.from(JSON.parse(data), "base64"));
          if (kind === "leds") seen.leds.push(JSON.parse(data));
        }
      }
    } catch {}
  })();
  /** The two lines of the last display event, as text. */
  const lines = () => {
    const d = seen.displays.at(-1);
    return d ? [d.subarray(0, 8).toString("latin1"), d.subarray(8, 14).toString("latin1")] : null;
  };
  return {
    ...service, request, status, seen, lines,
    async until(what, check, ms = 120_000) {
      for (const end = Date.now() + ms; !check(); await poll(5)) {
        if (status.state === "crashed") throw new Error(status.error);
        if (Date.now() > end) assert.fail(`timed out waiting for ${what}; the display shows ${JSON.stringify(lines())}`);
      }
    },
    /** `ms` of device time, as long as the ESX-1 runs. */
    async settle(ms) {
      const until = status.device_ms + ms;
      await this.until(`${ms} ms of device time`, () => status.device_ms >= until);
    },
    async press(row, column) {
      assert.equal((await request("POST", "/input", JSON.stringify({ kind: "button", row, column, down: true }))).status, 200);
      await this.settle(100);
      assert.equal((await request("POST", "/input", JSON.stringify({ kind: "button", row, column, down: false }))).status, 200);
      await this.settle(300);
    },
    async boot() {
      [seen.booted_ms, seen.starting] = [null, false];
      assert.equal((await request("POST", "/start", "{}")).status, 200);
      await this.until("the main loop", () => seen.booted_ms !== null);
    },
    async close() {
      events.abort();
      await service.stop();
    },
  };
}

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
