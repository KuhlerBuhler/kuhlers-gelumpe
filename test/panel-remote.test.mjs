import { test } from "node:test";
import assert from "node:assert/strict";
import { DeviceSession, panelRefusal } from "../src/session.mjs";
import { sha256 } from "../src/firmware.mjs";
import { BLECH } from "../src/protocol.mjs";
import { syxDec, readU32le } from "../src/bytes.mjs";
import { ramToFile } from "../src/map/address.mjs";
import { BLOCKS } from "../src/map/index.mjs";
import { findRemote, panelSteps, panel, command, KEY, ENCODER, RELEASE } from "../src/remote.mjs";
import { TOUCH_BUTTON } from "../data/panel.mjs";
import EXEC from "../data/exec.mjs";
import { simPort } from "./helpers.mjs";
import { remoteRuntime, signRemote, REMOTE } from "./e2e/support/remote-runtime.mjs";

// The emulator's drawing steers a real Electribe with the BLECH runtime (DeviceSession.panel). The device is the simulation
// of src/device.mjs; its EXEC stand-in runs the stubs of src/remote.mjs and plays the runtime: it takes the command word
// from the mailbox, counts it and keeps what it would hand to the firmware.

const MAILBOX = REMOTE.mailbox;
const MESSAGE_AT = REMOTE.message;
const FAST = { search: 200, read: 200, ack: 200, pattern: 400, global: 200, info: 100 };
const ZERO = await sha256(new Uint8Array(16));
const KNOWN = [{ version: [2, 2], fingerprints: [{ addr: 0xc0000040, length: 16, sha256: ZERO }] }];
const func = msg => msg[6];

/** A firmware image with the runtime's signature at `at` (tools/patch/script_remote.s); `full` the 1.3.8 runtime. */
const image = ({ signed = true, at, full = true } = {}) => (signed ? signRemote(new Uint8Array(0x200100), { at, full }) : new Uint8Array(0x200100));

/** The blue Electribe 2's profile: the same fingerprint, built "synth". */
const KNOWN_BLUE = [{ ...KNOWN[0], build: "synth" }];

const connect = async ({ bytes = image(), taken = true, known = KNOWN, ...options } = {}) => {
  const run = remoteRuntime({ taken });
  const rig = await simPort({ bytes, blech: true, execute: run.execute, ...options });
  const session = new DeviceSession({ port: rig.port, known, timeouts: FAST });
  await session.connect();
  return { ...rig, session, got: run.got };
};

/** The bytes of the stub buffer, which every run has to give back. */
const stubBuffer = sim => { const at = sim.locate(EXEC.stubAt, 64, "read"); return Array.from(at.buf.subarray(at.offset, at.offset + 64)); };

test("findRemote finds the signature in a device's RAM, also one that runs past the end of a page", async () => {
  for (const at of [0xc0157b18, 0xc0150300 + 0x1000 - 24 - 8]) {
    const bytes = image({ at });
    const read = async (addr, length) => bytes.slice(ramToFile(addr), ramToFile(addr) + length);
    assert.deepEqual(await findRemote(read), { mailbox: MAILBOX, message: MESSAGE_AT, testMode: 0xc015b7f0, osWait: 0xc0000b78 }, at.toString(16));
  }
  const empty = image({ signed: false });
  assert.equal(await findRemote(async (addr, length) => empty.slice(ramToFile(addr), ramToFile(addr) + length)), null);
});

test("each control of the drawing becomes the panel message the emulator service sends for it", () => {
  assert.deepEqual(panelSteps({ kind: "button", index: 9, down: true }), [{ message: [0, 9, 1, 0, 0] }]);
  assert.deepEqual(panelSteps({ kind: "button", index: 9, down: false }), [{ message: [0, 9, 0, 0, 0] }]);
  assert.deepEqual(panelSteps({ kind: "pad", index: 4, down: true, velocity: 100 }), [{ message: [4, 4, 0, 100, 1] }]);
  assert.deepEqual(panelSteps({ kind: "pad", index: 4, down: false }), [{ message: [4, 4, 0, 0, 0] }]);
  assert.deepEqual(panelSteps({ kind: "knob", index: 3, value: 200 }), [{ message: [2, 3, 0, 200, 0, 0xb7] }]);
  assert.deepEqual(panelSteps({ kind: "encoder", index: 2, delta: -3 }), [{ word: command(ENCODER, 2, -3) }]);
  assert.deepEqual(panelSteps({ kind: "touch", x: 600, y: 300, down: true }), [{ message: panel.key(TOUCH_BUTTON, true) }, { message: [5, 2, 88, 1, 44] }]);
  assert.deepEqual(panelSteps({ kind: "touch", x: 600, y: 300 }), [{ message: [5, 2, 88, 1, 44] }]);
  assert.deepEqual(panelSteps({ kind: "touch", down: false }), [{ message: panel.key(TOUCH_BUTTON, false) }]);
  // A runtime up to 1.3.7: a key goes as pressed and let go, on its press; knobs and pads it cannot take.
  assert.deepEqual(panelSteps({ kind: "button", index: 9, down: true }, { messages: false }), [{ word: command(KEY, 9) }]);
  assert.deepEqual(panelSteps({ kind: "button", index: 9, down: false }, { messages: false }), []);
  assert.throws(() => panelSteps({ kind: "pad", index: 0, down: true }, { messages: false }), RangeError);
  assert.throws(() => panelSteps({ kind: "knob", index: 0, value: 999 }), RangeError);
});

test("a held SHIFT, a pad, a knob, the dial and the touchpad reach the runtime in order; only the stub buffer is written and it is given back", async () => {
  const { session, sim, sent, got } = await connect();
  const before = stubBuffer(sim);
  sent.length = 0;
  for (const cmd of [
    { kind: "button", index: 0x0a, down: true },
    { kind: "button", index: 0x14, down: true },
    { kind: "button", index: 0x14, down: false },
    { kind: "button", index: 0x0a, down: false },
    { kind: "pad", index: 4, down: true, velocity: 90 },
    { kind: "pad", index: 4, down: false },
    { kind: "knob", index: 0, value: 200 },
    { kind: "encoder", index: 0, delta: 2 },
    { kind: "touch", x: 600, y: 300, down: true },
    { kind: "touch", x: 610, y: 320 },
    { kind: "touch", down: false },
  ]) await session.panel(cmd);
  assert.deepEqual(got, [
    { message: [0, 0x0a, 1, 0, 0] }, { message: [0, 0x14, 1, 0, 0] }, { message: [0, 0x14, 0, 0, 0] }, { message: [0, 0x0a, 0, 0, 0] },
    { message: [4, 4, 0, 90, 1] }, { message: [4, 4, 0, 0, 0] }, { message: [2, 0, 0, 200, 0] }, { word: command(ENCODER, 0, 2) },
    { message: [0, TOUCH_BUTTON, 1, 0, 0] }, { message: [5, 2, 88, 1, 44] }, { message: [5, 2, 98, 1, 64] }, { message: [0, TOUCH_BUTTON, 0, 0, 0] },
  ]);
  assert.deepEqual(stubBuffer(sim), before, "the bytes under the stub are back");
  const writes = sent.filter(m => func(m) === BLECH.BEGIN).map(m => readU32le(syxDec(m.slice(7, -1)), 0));
  assert.ok(writes.length && writes.every(a => a === EXEC.stubAt), "nothing but the stub buffer is written");
  const runs = sent.filter(m => func(m) === BLECH.EXEC).map(m => readU32le(syxDec(m.slice(7, -1)), 0));
  assert.ok(runs.every(a => a === EXEC.stubAt), "only the stub buffer runs");
  assert.ok(!sent.some(m => func(m) >= 0x52 && func(m) <= 0x57), "nothing of Hacktribe's");
});

test("a word the runtime does not take is taken back, everything held is let go, and the press fails with a reason", async () => {
  const { session, sim } = await connect({ taken: false });
  await assert.rejects(session.panel({ kind: "button", index: 0x0a, down: true }), e => e.kind === "panel" && /nicht angenommen/.test(e.message));
  const at = sim.locate(MAILBOX, 4, "read");
  assert.equal(readU32le(at.buf, at.offset), 0, "the mailbox holds no word that could run later");
});

test("the release after a word that was not taken is the runtime's RELEASE", async () => {
  const { session, got, sim } = await connect();
  // The runtime takes the release, not the press: the stand-in drops the first word.
  let first = true;
  const execute = sim.execute;
  sim.execute = addr => {
    if (first && readU32le(sim.locate(addr, 4, "read").buf, sim.locate(addr, 4, "read").offset) === 0xe59f201c) { first = false; return true; }
    return execute(addr);
  };
  await assert.rejects(session.panel({ kind: "pad", index: 2, down: true, velocity: 100 }), e => e.kind === "panel");
  assert.deepEqual(got, [{ word: command(RELEASE) }]);
});

test("a firmware without the runtime's remote is said in words, and nothing is written", async () => {
  const { session, sent } = await connect({ bytes: image({ signed: false }) });
  sent.length = 0;
  await assert.rejects(session.panel({ kind: "button", index: 0x0a, down: true }), e => e.kind === "panel" && /nimmt keine Tasten/.test(e.message));
  assert.ok(!sent.some(m => func(m) === BLECH.BEGIN || func(m) === BLECH.EXEC), "only reads went out");
  sent.length = 0;
  await assert.rejects(session.panel({ kind: "button", index: 0x0a, down: false }));
  assert.equal(sent.length, 0, "the search is not repeated");
});

test("a runtime up to 1.3.7 takes keys and the dial, and says what it cannot take", async () => {
  const { session, got } = await connect({ bytes: image({ full: false }) });
  await session.panel({ kind: "button", index: 0x0a, down: true });
  await session.panel({ kind: "button", index: 0x0a, down: false });
  await session.panel({ kind: "encoder", index: 0, delta: -1 });
  assert.deepEqual(got, [{ word: command(KEY, 0x0a) }, { word: command(ENCODER, 0, -1) }]);
  await assert.rejects(session.panel({ kind: "pad", index: 0, down: true, velocity: 100 }), e => /neuere BLECHTRIBE/.test(e.message));
});

test("without RAM access and on a blue Electribe with a BLECHTRIBE from before the stub buffer nothing is tried", async () => {
  const { session, sent } = await connect({ blech: false, hacktribe: false });
  sent.length = 0;
  await assert.rejects(session.panel({ kind: "button", index: 0x0a, down: true }), e => /kein BLECHTRIBE/.test(e.message));
  const blue = await connect({ model: 0x23, known: KNOWN_BLUE, stub: false });
  assert.equal(blue.session.device.build, "synth");
  assert.equal(blue.session.device.blech.flags & BLECH.FLAG_STUB, 0);
  assert.equal(panelRefusal(blue.session.device), "session.panel.blueOld");
  blue.sent.length = 0;
  await assert.rejects(blue.session.panel({ kind: "button", index: 0x0a, down: true }), e => e.kind === "panel" && /blauen Electribe ist zu alt/.test(e.message));
  assert.equal(sent.length + blue.sent.length, 0);
});

test("the blue Electribe with a current BLECHTRIBE is steered like the red: only the stub buffer is written and it is given back", async () => {
  const { session, sim, sent, got } = await connect({ model: 0x23, known: KNOWN_BLUE });
  assert.equal(session.device.build, "synth");
  assert.ok(session.device.blech.flags & BLECH.FLAG_STUB, "INFO says the stub buffer takes WRITE and EXEC");
  assert.equal(panelRefusal(session.device), null);
  const before = stubBuffer(sim);
  sent.length = 0;
  await session.panel({ kind: "button", index: 0x09, down: true });
  await session.panel({ kind: "button", index: 0x09, down: false });
  await session.panel({ kind: "encoder", index: 0, delta: 1 });
  assert.deepEqual(got, [{ message: [0, 9, 1, 0, 0] }, { message: [0, 9, 0, 0, 0] }, { word: command(ENCODER, 0, 1) }]);
  for (const m of sent.filter(m => func(m) === BLECH.BEGIN)) assert.equal(readU32le(syxDec(m.slice(7, -1)), 0), EXEC.stubAt, "writes go to the stub buffer only");
  assert.deepEqual(stubBuffer(sim), before);
});

test("the display is read from the picture the firmware sent, not from the one it is drawing", async () => {
  const { session, sim } = await connect();
  const { ram, sent } = BLOCKS.get("display").meta;
  sim.work.find(w => w.start === ram).bytes = new Uint8Array(1024).fill(1);
  sim.work.find(w => w.start === sent).bytes = new Uint8Array(1024).fill(7);
  assert.deepEqual(await session.readDisplay(), new Uint8Array(1024).fill(7));
});

test("a read of the display in flight is waited for, not refused", async () => {
  const { session, got } = await connect();
  const reading = session.readDisplay();
  await session.panel({ kind: "button", index: 0x0a, down: true });
  await reading;
  assert.deepEqual(got, [{ message: [0, 0x0a, 1, 0, 0] }]);
});
