import { test } from "node:test";
import assert from "node:assert/strict";
import { inputOf, packShade, unpackShade, pack, unpack, steerHost, steerGuest, LONGEST } from "../site/app/steer.mjs";

/** The drawing's side of the emulator panel (site/app/emulator.mjs, follow and input). */
function drawing(shown = {}) {
  const inputs = [];
  let follower = null;
  return {
    inputs, input: cmd => inputs.push(cmd), change: change => follower?.(change),
    follow(f) { follower = f; f({ ...shown }); return () => { follower = null; }; },
  };
}
const settle = () => new Promise(r => setTimeout(r, 30));
// Noise does not pack: the worst case for the line.
let noise = 1;
const shade = Uint8Array.from({ length: 128 * 64 }, () => (noise = noise * 48271 % 0x7fffffff) >> 12 & 15);
const leds = Object.fromEntries(Array.from({ length: 160 }, (_, i) => [i, 255]));

test("only the drawing's own inputs come through, with nothing else in them", () => {
  assert.deepEqual(inputOf({ kind: "button", index: 3, down: true, text: "x" }), { kind: "button", index: 3, down: true });
  assert.deepEqual(inputOf({ kind: "touch", x: 0.5, y: 0.25 }), { kind: "touch", x: 0.5, y: 0.25 });
  for (const bad of [null, "button", {}, { kind: "power", down: true }, { kind: "toString" }, { kind: "button", index: "3", down: true }, { kind: "knob", index: 1, value: null }]) {
    assert.equal(inputOf(bad), null, JSON.stringify(bad));
  }
});

test("the display's levels survive the way, and the largest picture fits into one text", async () => {
  assert.deepEqual(unpackShade(await unpack(await pack(packShade(shade)))), shade);
  const texts = [];
  const host = steerHost(async text => texts.push(text), drawing({ picture: { shade, light: [255, 255, 255] }, leds, power: true }));
  await settle();
  host.stop();
  assert.equal(texts.length, 2);
  for (const text of texts) assert.ok(text.length <= LONGEST, String(text.length));
});

test("the next picture waits until the phone has drawn the last one, and only the newest goes", async () => {
  const sent = [];
  const panel = drawing({ power: true });
  const host = steerHost(async text => { sent.push(JSON.parse(text)); return true; }, panel);
  panel.change({ leds: { 1: 10 } });
  panel.change({ leds: { 1: 20 } });
  await settle();
  assert.deepEqual(sent, [{ power: true, ask: 1 }]);
  host.hear({ drawn: 1 });
  await settle();
  assert.deepEqual(sent.slice(1), [{ leds: { 1: 20 }, ask: 1 }]);
  host.stop();
});

test("what the line does not take is sent again, with what has changed since", async () => {
  const sent = [];
  let full = true;
  const panel = drawing({ power: true, leds: { 1: 10 } });
  const host = steerHost(async text => { if (full) return false; sent.push(JSON.parse(text)); return true; }, panel);
  await settle();
  full = false;
  panel.change({ leds: { 1: 20 } });
  await new Promise(r => setTimeout(r, 200));
  assert.deepEqual(sent, [{ power: true, leds: { 1: 20 }, ask: 1 }]);
  host.stop();
});

test("what the phone holds down is let go when the connection ends", () => {
  const panel = drawing();
  const host = steerHost(async () => true, panel);
  for (const input of [{ kind: "button", index: 3, down: true }, { kind: "pad", index: 1, down: true, velocity: 100 }, { kind: "pad", index: 1, down: false }, { kind: "touch", x: 0, y: 0, down: true }]) host.hear({ input });
  panel.inputs.length = 0;
  host.stop();
  assert.deepEqual(panel.inputs, [{ kind: "button", index: 3, down: false }, { kind: "touch", down: false }]);
});

test("the phone draws what it gets and says so", async () => {
  const done = [];
  const note = name => (...args) => { done.push([name, ...args]); };
  const panel = Object.fromEntries(["external", "setPower", "drawLeds", "turnKnobs", "drawBytes", "drawShade"].map(name => [name, note(name)]));
  const sent = [];
  const guest = steerGuest(async text => { sent.push(JSON.parse(text)); return true; }, panel, { onPower: note("power"), onWhy: note("why") });
  await done[0][3].steer({ kind: "encoder", index: 0, delta: 1 });
  assert.deepEqual(sent, [{ input: { kind: "encoder", index: 0, delta: 1 } }]);
  done.length = 0;
  guest.hear({ power: true, leds: { 1: 2 } });
  assert.equal(sent.length, 1, "nobody asked");
  await guest.hear({ bytes: await pack(Uint8Array.of(1, 2)), light: null, ask: 1 });
  assert.deepEqual(sent[1], { drawn: 1 });
  assert.deepEqual(done, [["setPower", true], ["power", true], ["drawLeds", { 1: 2 }], ["drawBytes", Uint8Array.of(1, 2), null]]);
  guest.stop();
  assert.deepEqual(done.at(-1), ["external", false]);
});
