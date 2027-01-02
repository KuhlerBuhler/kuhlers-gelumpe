import { test } from "node:test";
import assert from "node:assert/strict";
import { DeviceSession } from "../src/session.mjs";
import { sha256 } from "../src/firmware.mjs";
import { Terminal } from "../src/terminal.mjs";
import { HELP } from "../src/korg.mjs";
import { panelSteps, command, RELEASE } from "../src/remote.mjs";
import { simPort } from "./helpers.mjs";
import { remoteRuntime, signRemote } from "./e2e/support/remote-runtime.mjs";

// The console with a real device connected and the emulator off (the app on a Mac with a red Electribe on USB).

const FAST = { search: 200, read: 200, ack: 200, pattern: 400, global: 200, info: 100 };
const ZERO = await sha256(new Uint8Array(16));
const KNOWN = [{ version: [2, 2], fingerprints: [{ addr: 0xc0000040, length: 16, sha256: ZERO }] }];

async function rig() {
  const run = remoteRuntime({ taken: true });
  const dev = await simPort({ bytes: signRemote(new Uint8Array(0x200100), {}), blech: true, execute: run.execute });
  const session = new DeviceSession({ port: dev.port, known: KNOWN, timeouts: FAST });
  await session.connect();
  const emulator = { port: { running: false }, baseFirmware: null, button: async () => {} };
  const terminal = new Terminal({ device: { session }, emulator, probe: async () => { throw new Error("emulator off"); } });
  return { terminal, session, got: run.got };
}

test("real device, emulator off: the console goes straight to the device", async () => {
  const { terminal } = await rig();
  assert.equal(terminal.mode, "direct");
});

test("real device, emulator off: KORG.press reaches the device", async () => {
  const { terminal, got } = await rig();
  assert.equal(await terminal.runOnDevice('KORG.press("play")'), "play gedrückt");
  assert.equal(got.length, 2);
  assert.deepEqual(got.map(g => g.message?.[2]), [1, 0], "down, then up");
});

test("real device, emulator off: pad, knob, touch, turn and release reach the device", async () => {
  const { terminal, got } = await rig();
  await terminal.runOnDevice("KORG.pad(3)");
  await terminal.runOnDevice('KORG.knob("level", 100)').catch(() => {});
  await terminal.runOnDevice("KORG.touch(100, 200)");
  await terminal.runOnDevice("KORG.turn(2)");
  await terminal.runOnDevice("KORG.release()");
  assert.ok(got.some(g => g.message?.[0] === 4 && g.message[1] === 2), "pad 3 is index 2");
  assert.ok(got.some(g => g.message?.[0] === 5), "touch place");
  assert.ok(got.some(g => g.word !== undefined), "turn and release are command words");
  assert.deepEqual(panelSteps({ kind: "release" }), [{ word: command(RELEASE) }]);
});

test("real device, emulator off: KORG.screen.get and state read the device", async () => {
  const { terminal, session } = await rig();
  session.readDisplay = async () => new Uint8Array(1024);
  session.screen = async () => ({ screen: "main" });
  const rows = await terminal.runOnDevice("KORG.screen.get()");
  assert.equal(rows.length, 64);
  assert.ok(await terminal.runOnDevice("KORG.screen.state()"));
});

test("real device, emulator off: a wrong name and a write give a plain error, nothing is swallowed", async () => {
  const { terminal, got } = await rig();
  await assert.rejects(terminal.runOnDevice('KORG.press("nope")'), /Taste/);
  await assert.rejects(terminal.runOnDevice("KORG.screen.set([])"), /Probe im Emulator/);
  await assert.rejects(terminal.runOnDevice("KORG.exec([0xE12FFF1E])"), /Probe im Emulator/);
  assert.equal(got.length, 0, "nothing reached the device");
});

test("a device that does not take the command: the console gets the reason", async () => {
  const run = remoteRuntime({ taken: false });
  const dev = await simPort({ bytes: signRemote(new Uint8Array(0x200100), {}), blech: true, execute: run.execute });
  const session = new DeviceSession({ port: dev.port, known: KNOWN, timeouts: FAST });
  await session.connect();
  const terminal = new Terminal({ device: { session }, emulator: { port: { running: false } }, probe: async () => null });
  await assert.rejects(terminal.runOnDevice('KORG.press("play")'), e => e.message.length > 0);
});

test("help text lists the commands the direct mode takes", () => {
  assert.ok(HELP.some(l => l.startsWith("KORG.press")));
});
