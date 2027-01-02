import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { PATCH_FORMAT, fromHex } from "../src/patch.mjs";

// The USB interrupt handler clears only what it has read (tools/patch/usb_interrupts.py, docs/hintergrund/usb.md). What it does to
// the link is checked in the emulator: usb_interrupt_cases in tools/emu/sysex_cases.py.
const read = path => JSON.parse(readFileSync(new URL(`../${path}`, import.meta.url), "utf8"));
const file = addr => addr - 0xc0000000 + 0x100;
const words = hex => {
  const bytes = fromHex(hex);
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
  return Array.from({ length: bytes.length / 4 }, (_, i) => view.getUint32(4 * i, true));
};

for (const [name, path, set, builds, clear] of [
  ["red", "data/patches/usb-interrupts.json", "data/patches/blech.json", ["hacktribe", "stock"], 0xc001f468],
  ["blue", "data/patches/usb-interrupts-synth.json", "data/patches/blech-synth.json", ["synth"], 0xc001ad90],
]) {
  test(`the ${name} patch puts INTCLRR = read | ~INTMSKR over the clear routine and is in the set`, () => {
    const patch = read(path);
    assert.equal(patch.format, PATCH_FORMAT);
    assert.equal(patch.id, "usb-interrupts");
    assert.deepEqual(patch.builds, builds);
    assert.equal(patch.hooks, undefined);
    assert.equal(patch.startPhase, undefined);
    assert.deepEqual(patch.ram, []);
    assert.equal(patch.changes.length, 1);
    assert.equal(patch.changes[0].file, file(clear));
    assert.deepEqual(words(patch.changes[0].bytes), [0xe590202c, 0xe51b100c, 0xe1e02002, 0xe1822001, 0xe5802028, 0xe12fff1e]);
    assert.ok(read(set).patches.includes(path));
  });
}
