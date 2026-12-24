import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { PATCH_FORMAT, fromHex } from "../src/patch.mjs";

// An event is put into Korg's queue with interrupts off (tools/patch/event_queue.py). That two events put at the same time both
// arrive is checked in the emulator: event_queue_part in tools/emu/menu_cases.py.
const read = path => JSON.parse(readFileSync(new URL(`../${path}`, import.meta.url), "utf8"));

for (const [name, path, set, builds, put] of [
  ["red", "data/patches/event-queue.json", "data/patches/blech.json", ["hacktribe", "stock"], 0xc0070978],
  ["blue", "data/patches/event-queue-synth.json", "data/patches/blech-synth.json", ["synth"], 0xc00639c8],
]) {
  test(`the ${name} patch locks the event queue's put, stays inside the function and is in the set`, () => {
    const patch = read(path);
    assert.equal(patch.format, PATCH_FORMAT);
    assert.equal(patch.id, "event-queue");
    assert.deepEqual(patch.builds, builds);
    assert.deepEqual(patch.ram, []);
    assert.equal(patch.changes.length, 1);
    assert.equal(patch.changes[0].file, put - 0xc0000000 + 0x100);
    const bytes = fromHex(patch.changes[0].bytes);
    assert.ok(bytes.length <= 18 * 4);
    assert.deepEqual(patch.startPhase.map(s => [s.file, s.length]), [[patch.changes[0].file, bytes.length]]);
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
    const words = Array.from({ length: bytes.length / 4 }, (_, i) => view.getUint32(4 * i, true));
    assert.deepEqual(words.slice(0, 4), [0xe10fc000, 0xe38c2080, 0xe121f002, 0xe5903004]);
    assert.deepEqual(words.slice(-2), [0xe121f00c, 0xe12fff1e]);
    assert.ok(read(set).patches.includes(path));
  });
}
