import { test } from "node:test";
import assert from "node:assert/strict";
import { readInputs } from "../src/inputs.mjs";
import { SimDevice } from "../src/device.mjs";
import { panelSteps } from "../src/remote.mjs";

const QUEUE = 0xc033e57c;

/** The stand-in device's panel queue; counts the reads. */
function device() {
  const sim = new SimDevice();
  const reads = [];
  const read = async (addr, length) => {
    reads.push([addr, length]);
    const w = sim.work.find(area => addr >= area.start && addr + length <= area.start + area.bytes.length);
    return w.bytes.slice(addr - w.start, addr - w.start + length);
  };
  return { sim, read, reads };
}
const knob = (index, value) => [2, index, value >> 8, value & 0xff];

test("the first read gives where the knobs were last turned to, the next only what came since", async () => {
  const { sim, read, reads } = device();
  sim.panelMessage(knob(0, 10));
  sim.panelMessage(knob(0, 200));
  sim.panelMessage(knob(10, 255));
  const first = await readInputs(read);
  assert.deepEqual(first, { at: 24, knobs: { 0: 200, 10: 255 } });
  reads.length = 0;
  assert.deepEqual(await readInputs(read, first.at), { at: 24, knobs: {} });
  assert.deepEqual(reads, [[QUEUE, 0x1a]], "nothing turned: only the queue's head is read");
  sim.panelMessage(knob(3, 77));
  assert.deepEqual(await readInputs(read, first.at), { at: 32, knobs: { 3: 77 } });
});

test("keys, encoders, pads, a plugin and the drawing itself turn no knob", async () => {
  const { sim, read } = device();
  for (const m of [[0, 2, 1], [1, 2, 0, 1], [4, 5, 0, 90, 1], [5, 1, 20, 2, 30], [...knob(4, 99), 0, 0, 0, 0xb7], panelSteps({ kind: "knob", index: 5, value: 200 })[0].message]) sim.panelMessage(m);
  assert.deepEqual((await readInputs(read)).knobs, {});
});

test("a long backlog comes in parts, and the queue is followed past its end", async () => {
  const { sim, read, reads } = device();
  for (let i = 0; i < 1020; i++) sim.panelMessage(knob(1, i % 256));
  let at = 0, calls = 0, knobs = {};
  do { ({ at, knobs } = await readInputs(read, at)); calls++; } while (at !== 1020 * 8);
  assert.equal(calls, 16);
  assert.deepEqual(knobs, { 1: 1019 % 256 });
  assert.ok(reads.every(([, length]) => length <= 512));
  for (let i = 0; i < 6; i++) sim.panelMessage(knob(i, 100 + i));
  const end = await readInputs(read, at);
  assert.deepEqual(end, { at: 0, knobs: { 0: 100, 1: 101, 2: 102, 3: 103 } });
  assert.deepEqual(await readInputs(read, end.at), { at: 16, knobs: { 4: 104, 5: 105 } });
});

test("memory that is no panel queue is refused before the messages are read", async () => {
  let reads = 0;
  await assert.rejects(readInputs(async (addr, length) => { reads++; return new Uint8Array(length); }), /nicht zu erkennen/);
  assert.equal(reads, 1);
});
