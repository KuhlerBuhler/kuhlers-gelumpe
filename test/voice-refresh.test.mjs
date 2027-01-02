import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { PATCH_FORMAT, fromHex } from "../src/patch.mjs";
import { CHAINS } from "../data/hooks.mjs";

// The rest rate for steady parts (docs/messungen/2026-12-03-voice-refresh.md): a part at rest gets every 8th visit of the VoiceTask.
const read = path => JSON.parse(readFileSync(new URL(`../${path}`, import.meta.url), "utf8"));
const PATCH = read("data/patches/voice-refresh.json");
const SET = read("data/patches/blech.json");
const HEADER = 0x100;
const IMAGE = 0xc0000000;
const CODE = 0x1d7100;               // file offset of 0xC01D7000
const CODE_END = 0x1d7340;           // 0xC01D7240, where the patch's state starts
const SEND = 0x14de8;                // 0xC0014CE8, the first instruction of the mailbox wrapper
const CALLS = [0x97074, 0x9707c, 0x9711c];   // 0xC0096F74 (the poll), 0xC0096F7C and 0xC009701C (the refresh)

/** Where the branch a change writes goes, as a file offset, and whether it links. */
function branch(change) {
  const word = Buffer.from(fromHex(change.bytes)).readUInt32LE(0);
  const at = change.file - HEADER + IMAGE;
  return { link: word >>> 24 === 0xeb, jump: word >>> 24 === 0xea, to: at + 8 + (((word & 0xffffff) << 8) >> 8) * 4 - IMAGE + HEADER };
}

test("the voice-refresh patch has the v1 format, is for both red builds and copies nothing of the firmware", () => {
  assert.equal(PATCH.format, PATCH_FORMAT);
  assert.equal(PATCH.id, "voice-refresh");
  assert.deepEqual(PATCH.builds, ["hacktribe", "stock"]);
  for (const change of PATCH.changes) assert.equal(change.copy, undefined);
});

test("a jump at the mailbox wrapper and three calls in the VoiceTask's services go into its code", () => {
  const [code, send, ...calls] = PATCH.changes;
  assert.equal(code.file, CODE);
  const end = code.file + fromHex(code.bytes).length;
  assert.ok(end <= CODE_END);
  assert.equal(send.file, SEND);
  assert.ok(branch(send).jump && branch(send).to >= CODE && branch(send).to < end);
  assert.deepEqual(calls.map(c => c.file), CALLS);
  for (const call of calls) assert.ok(branch(call).link && branch(call).to >= CODE && branch(call).to < end, call.note);
});

test("every change lies in a start phase span with a reason, and its memory is declared behind its code", () => {
  for (const change of PATCH.changes) {
    const length = fromHex(change.bytes).length;
    const span = PATCH.startPhase.find(s => s.file <= change.file && change.file + length <= s.file + s.length);
    assert.ok(span?.why, change.note);
  }
  assert.deepEqual(PATCH.ram.map(area => [Number(area.at), area.length]), [[0xc01d7240, 0x40], [0xc01d7400, 0x700]]);
});

test("its hooks are in the register and the BLECH set carries it", () => {
  const sites = Object.values(CHAINS).flat().flatMap(stage => stage.sites);
  for (const hook of PATCH.hooks) assert.ok(CHAINS[hook.chain] && sites.includes(Number(hook.site)), hook.site);
  assert.deepEqual(PATCH.hooks.map(h => Number(h.site) - IMAGE + HEADER), [SEND, ...CALLS]);
  assert.ok(SET.patches.includes("data/patches/voice-refresh.json"));
});
