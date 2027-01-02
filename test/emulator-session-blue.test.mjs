import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { isDeepStrictEqual } from "node:util";
import { DeviceSession } from "../src/session.mjs";
import { applyPatches } from "../src/patch.mjs";
import { TIMEOUTS } from "../src/sender.mjs";
import { startEmulator } from "./support/emu.mjs";

// The screen read and the LED mirror on the blue Electribe 2: Korg's 2.02 of the blue (E2_BLUE_VSB) with BLECH's SysEx
// commands, in the emulator over the emulated DIN MIDI (measure:2026-10-09/menuezustand, measure:2026-10-14/led-zustand-ram).
const local = process.env.E2_LOCAL_REQUIRED === "1" || process.env.E2_EMU_REQUIRED === "1";
const blue = process.env.E2_BLUE_VSB;
const skip = !local ? "emulation only runs in test:local or test:emu" : !blue ? "E2_BLUE_VSB not set" : false;

let emu, dir;
before(async () => {
  if (skip) return;
  const patch = JSON.parse(readFileSync(new URL("../data/patches/blech-sysex-synth.json", import.meta.url), "utf8"));
  const res = await applyPatches(new Uint8Array(readFileSync(blue)), [patch]);
  assert.equal(res.ok, true, res.reasons?.join(" "));
  dir = mkdtempSync(join(tmpdir(), "gelumpe-blue-session-"));
  writeFileSync(join(dir, "SYSTEM.VSB"), res.bytes);
  emu = await startEmulator(join(dir, "SYSTEM.VSB"));
});
after(async () => {
  await emu?.stop();
  if (dir) rmSync(dir, { recursive: true, force: true });
});

const PATIENT = Object.fromEntries(Object.entries(TIMEOUTS).map(([kind, ms]) => [kind, kind === "quiet" ? ms : ms * 10]));

async function session() {
  const s = new DeviceSession({ port: emu.port, timeouts: PATIENT });
  const device = await s.connect();
  assert.deepEqual([device.build, device.ram], ["synth", "blech"]);
  return s;
}

const settle = ms => emu.settle(ms);
async function press(index) {
  await emu.input({ kind: "button", index, down: true });
  await settle(150);
  await emu.input({ kind: "button", index, down: false });
  await settle(400);
}

test("blue emulator session: the screen read follows the menu, the part and the IFX TYPE window", { skip }, async () => {
  const s = await session();
  await press(0x0d);                               // EXIT to the main screen
  const main = await s.screen();
  assert.deepEqual([main.mode, main.overlay, main.part], [1, null, 0]);
  await press(0x0f);                               // Part ►
  assert.equal((await s.screen()).part, 1, "the selected part follows Part ►");
  await press(0x0b);                               // Part ◄
  await press(0x09);                               // MENU
  for (let i = 0; i < 5; i++) await press(0x0c);   // Edit ►
  const mfx = await s.screen();
  assert.deepEqual([mfx.mode, mfx.pageName, mfx.overlay, mfx.part], [3, "MFX TYPE", null, 0]);
  assert.equal(mfx.fx?.kind, "mfx");
  await emu.input({ kind: "encoder", index: 0, delta: 1 });
  await settle(400);
  assert.equal((await s.screen()).fx.slot, mfx.fx.slot + 1, "the dial moves the master effect the read names");
  await press(0x0d);                               // EXIT
  await emu.input({ kind: "encoder", index: 4, delta: 1 });
  await settle(300);
  const ifx = await s.screen();
  assert.equal(ifx.mode, 1);
  assert.equal(ifx.overlay?.kind, 23, JSON.stringify(ifx));
  assert.equal(ifx.fx?.kind, "ifx");
});

test("blue emulator session: the LEDs read from RAM are the ones the firmware sent the panel, and follow the keys", { skip }, async () => {
  const s = await session();
  const onPanel = leds => Object.fromEntries(Object.entries(leds).filter(([i, v]) => v && Number(i) < 0x4c));
  // As on the red (test/emulator-session.test.mjs): the read has to match one of the states the panel was sent around it.
  const agree = async () => {
    const mark = emu.ledMark();
    const read = await s.readLeds();
    await emu.settle(100);
    const states = emu.ledsSince(mark).map(onPanel);
    assert.ok(states.some(state => isDeepStrictEqual(read, state)),
      `the table read ${JSON.stringify(read)} is none of the states the panel was sent ${JSON.stringify(states)}`);
    return read;
  };
  await press(0x0d);                               // EXIT to the main screen
  const idle = await agree();
  assert.equal(idle[1], 255, "the OSC encoder LED is lit on the main screen");
  assert.equal(idle[0x09], undefined, "PLAY is dark");
  await press(0x02);                               // PLAY
  const playing = await agree();
  assert.equal(playing[0x09], 255, "PLAY is lit");
  assert.equal(playing[0x15], 255, "and its blue LED");
  await press(0x01);                               // STOP
  assert.equal((await agree())[0x09], undefined, "PLAY is dark again");
});

test("blue emulator session: the knobs turned on the panel are read from RAM", { skip }, async () => {
  const s = await session();
  for (let i = 0; i < 16; i++) await s.readInputs();
  await emu.input({ kind: "knob", index: 3, value: 200 });
  await emu.input({ kind: "knob", index: 10, value: 7 });
  await settle(100);
  assert.deepEqual(await s.readInputs(), { 3: 200, 10: 7 });
});
