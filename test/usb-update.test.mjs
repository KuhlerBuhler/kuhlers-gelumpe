import { test } from "node:test";
import assert from "node:assert/strict";
import { DeviceSession } from "../src/session.mjs";
import { fetchUpdateFile, storeUpdateFile, storeDoom, VOID_SIZE } from "../src/usb-update.mjs";
import { BLECH } from "../src/protocol.mjs";
import { simPort } from "./helpers.mjs";

// The update over USB (src/usb-update.mjs) against the simulation of BLECH's FILE commands (src/device.mjs), which follows the
// firmware's (tools/patch/blech_sysex.py, checked in the emulator by sysex_cases.py file_cases).
const FAST = { search: 200, read: 200, ack: 200, pattern: 400, global: 200, info: 100 };
const image = new Uint8Array(0x200100);
const fill = (n, seed) => Uint8Array.from({ length: n }, (_, i) => (i * 31 + seed) & 0xff);

async function device(card, options = {}) {
  const rig = await simPort({ bytes: image, blech: true, card, ...options });
  const session = new DeviceSession({ port: rig.port, known: [], timeouts: FAST });
  await session.connect();
  return { ...rig, session };
}

test("the first update over USB reads SYSTEM.VSB, writes the patched file and keeps the unpatched one beside it", async () => {
  const unpatched = fill(70000, 1);
  const card = new Map([["SYSTEM.VSB", unpatched]]);
  const { session } = await device(card);
  const seen = [];
  const got = await fetchUpdateFile(session, (done, total) => seen.push([done, total]));
  assert.equal(got.fromOriginal, false);
  assert.deepEqual(got.bytes, unpatched);
  assert.deepEqual(seen.at(-1), [70000, 70000]);
  assert.ok(seen.length >= 3, "read in blocks");
  const patched = fill(70000, 2);
  await storeUpdateFile(session, patched, got.bytes);
  assert.deepEqual(card.get("SYSTEM.VSB"), patched);
  assert.deepEqual(card.get("ORIGINAL.BIN"), unpatched);
});

test("a later update starts from ORIGINAL.BIN and leaves it as it is", async () => {
  const unpatched = fill(5000, 3);
  const card = new Map([["SYSTEM.VSB", fill(5000, 4)], ["ORIGINAL.BIN", unpatched]]);
  const { session } = await device(card);
  const got = await fetchUpdateFile(session);
  assert.equal(got.fromOriginal, true);
  assert.deepEqual(got.bytes, unpatched);
  const patched = fill(4000, 5);
  await storeUpdateFile(session, patched, null);
  assert.deepEqual(card.get("SYSTEM.VSB"), patched, "a shorter file replaces the longer one whole");
  assert.deepEqual(card.get("ORIGINAL.BIN"), unpatched);
});

test("without SYSTEM.VSB on the card, or without the FILE commands on the device, the page is told why", async () => {
  const { session } = await device(new Map());
  await assert.rejects(fetchUpdateFile(session), /fehlt die Datei SYSTEM\.VSB/);
  const old = await device(null);
  await assert.rejects(fetchUpdateFile(old.session), /zu alt für Updates über USB/);
});

test("a firmware from before 1.4.6, which sends no FatFs result, still starts the first update from SYSTEM.VSB", async () => {
  const unpatched = fill(5000, 1);
  const card = new Map([["SYSTEM.VSB", unpatched]]);
  card.noCodes = true; // status 6 with 0 in the CRC word for the missing ORIGINAL.BIN
  const { session } = await device(card);
  const got = await fetchUpdateFile(session);
  assert.equal(got.fromOriginal, false);
  assert.deepEqual(got.bytes, unpatched);
});

test("a card error on reading ORIGINAL.BIN stops the update instead of starting from the patched SYSTEM.VSB", async () => {
  const card = new Map([["SYSTEM.VSB", fill(5000, 4)], ["ORIGINAL.BIN", fill(5000, 3)]]);
  card.errors = { "ORIGINAL.BIN": 1 }; // FatFs FR_DISK_ERR instead of the file
  const { session } = await device(card);
  await assert.rejects(fetchUpdateFile(session), e => e.code === 1);
});

/** At the DATA message to `file` after `blocks` good ones the device misbehaves once: `how(sim, reply)` gives what it answers instead (null for silence). */
function failAfter(sim, file, blocks, how) {
  const own = sim.fileCommand.bind(sim);
  let seen = 0;
  sim.fileCommand = (cmd, payload) => {
    const into = cmd === BLECH.DATA ? sim.blechPending?.file : null;
    const reply = own(cmd, payload);
    if (into !== file || ++seen !== blocks + 1) return reply;
    return how(sim, reply);
  };
}

const zeros = new Uint8Array(VOID_SIZE);

test("every file of the update is read back and checked before it counts", async () => {
  const unpatched = fill(70000, 1);
  const card = new Map([["SYSTEM.VSB", unpatched]]);
  const { session, sent } = await device(card);
  const got = await fetchUpdateFile(session);
  const before = sent.length;
  await storeUpdateFile(session, fill(70000, 2), got.bytes);
  const reads = sent.slice(before).filter(m => m[6] === BLECH.FILE_READ || m[6] === BLECH.FILE_READ_STREAM).length;
  assert.ok(reads >= 4, `sizes and the bytes of both files read back, ${reads} requests`);
  assert.deepEqual(card.get("SYSTEM.VSB"), fill(70000, 2));
});

test("a card error in the middle of SYSTEM.VSB leaves no half file: it is made zero bytes that no update takes", async () => {
  const card = new Map([["SYSTEM.VSB", fill(70000, 1)], ["ORIGINAL.BIN", fill(70000, 3)]]);
  const { session, sim } = await device(card);
  failAfter(sim, "SYSTEM.VSB", 1, s => {
    const now = s.card.get("SYSTEM.VSB");
    s.card.set("SYSTEM.VSB", now.subarray(0, now.length - 100));        // the card took the block only in part
    return s.blechReply(BLECH.R_DATA, BLECH.STATUS.FILE, 0, 0, 0x81);
  });
  await assert.rejects(storeUpdateFile(session, fill(70000, 2), null), e => e.status === BLECH.STATUS.FILE);
  sim.fileCommand = Object.getPrototypeOf(sim).fileCommand.bind(sim);
  assert.deepEqual(card.get("SYSTEM.VSB"), zeros);
  assert.deepEqual(card.get("ORIGINAL.BIN"), fill(70000, 3), "ORIGINAL.BIN stays for the next try");
  assert.equal((await fetchUpdateFile(session)).fromOriginal, true, "the next update starts from ORIGINAL.BIN");
});

test("a line that goes dead in the middle leaves SYSTEM.VSB short, which update-guard refuses by its size", async () => {
  const card = new Map([["SYSTEM.VSB", fill(0x200100, 1)]]);
  const { session, sim } = await device(card);
  let dead = false;
  failAfter(sim, "SYSTEM.VSB", 2, () => { dead = true; return null; });
  const own = sim.handle.bind(sim);
  sim.handle = data => (dead ? null : own(data));
  await assert.rejects(storeUpdateFile(session, fill(0x200100, 2), null));
  const left = card.get("SYSTEM.VSB");
  assert.ok(left.length < 0x200100, `${left.length} bytes left on the card`);
});

test("a SYSTEM.VSB that reads back with other bytes than were sent is made zero bytes and the page is told", async () => {
  const card = new Map([["SYSTEM.VSB", fill(70000, 1)], ["ORIGINAL.BIN", fill(70000, 3)]]);
  const { session, sim } = await device(card);
  failAfter(sim, "SYSTEM.VSB", 2, (s, reply) => {
    s.card.get("SYSTEM.VSB")[40000] ^= 0xff;                           // a block landed wrong, its own CRC was fine
    return reply;
  });
  await assert.rejects(storeUpdateFile(session, fill(70000, 2), null), /nicht vollständig auf der SD-Karte/);
  assert.deepEqual(card.get("SYSTEM.VSB"), zeros);
  assert.deepEqual(card.get("ORIGINAL.BIN"), fill(70000, 3));
});

test("an ORIGINAL.BIN that does not come back whole stops the update before SYSTEM.VSB is touched", async () => {
  const unpatched = fill(70000, 1);
  const card = new Map([["SYSTEM.VSB", unpatched]]);
  const { session, sim } = await device(card);
  const got = await fetchUpdateFile(session);
  failAfter(sim, "ORIGINAL.BIN", 2, (s, reply) => {
    const now = s.card.get("ORIGINAL.BIN");
    s.card.set("ORIGINAL.BIN", now.subarray(0, now.length - 1));
    return reply;
  });
  await assert.rejects(storeUpdateFile(session, fill(70000, 2), got.bytes), /nicht vollständig/);
  assert.deepEqual(card.get("SYSTEM.VSB"), unpatched, "SYSTEM.VSB untouched");
  assert.deepEqual(card.get("ORIGINAL.BIN"), zeros);
  const again = await fetchUpdateFile(session);
  assert.equal(again.fromOriginal, false, "the voided ORIGINAL.BIN counts as missing");
  assert.deepEqual(again.bytes, unpatched);
});

test("Doom goes onto the card as KORG/blechtribe/Doom/doom.wad and doom.bin, the wad first, the update file stays", async () => {
  const system = fill(3000, 6);
  const card = new Map([["SYSTEM.VSB", system], ["doom.bin", fill(90000, 7)]]);
  const { session } = await device(card);
  const bin = fill(70000, 8), wad = fill(0x210000, 9);
  const seen = [];
  await storeDoom(session, { bin, wad }, (done, total) => seen.push([done, total]));
  assert.deepEqual(card.get("doom.wad"), wad, "past the size of a VSB");
  assert.deepEqual(card.get("doom.bin"), bin, "an older, longer doom.bin is made anew");
  assert.deepEqual(card.get("SYSTEM.VSB"), system);
  assert.deepEqual(seen.at(-1), [bin.length + wad.length, bin.length + wad.length]);
  assert.ok(seen.findIndex(([done]) => done > wad.length) > seen.findIndex(([done]) => done === wad.length), "doom.bin after the wad");
});

test("a stopped Doom send leaves no doom.bin, and a BLECHTRIBE from before the Doom files is told so", async () => {
  const card = new Map();
  const { session } = await device(card);
  const stop = new AbortController();
  const wad = fill(100000, 10);
  await assert.rejects(storeDoom(session, { bin: fill(100, 11), wad }, done => { if (done >= 0x8000) stop.abort(); }, stop.signal));
  assert.equal(card.has("doom.bin"), false);
  const old = await device(new Map());
  old.sim.doom = false;
  await assert.rejects(storeDoom(old.session, { bin: fill(100, 12), wad: fill(100, 13) }), /kann Doom noch nicht über USB/);
});

test("an empty or void-sized file is refused before the card is touched", async () => {
  const card = new Map([["SYSTEM.VSB", fill(0x200100, 1)]]);
  const { session } = await device(card);
  for (const bad of [new Uint8Array(0), new Uint8Array(VOID_SIZE)]) {
    await assert.rejects(storeUpdateFile(session, bad, null), /keine ganze Firmware-Datei/);
    await assert.rejects(storeUpdateFile(session, fill(70000, 2), bad), /keine ganze Firmware-Datei/);
  }
  assert.deepEqual(card.get("SYSTEM.VSB"), fill(0x200100, 1), "SYSTEM.VSB on the card is untouched");
});
