import { test } from "node:test";
import assert from "node:assert/strict";
import { DeviceSession } from "../src/session.mjs";
import { bootFileName, deleteBootFile, listBootFiles, storeBootFile } from "../src/usb-update.mjs";
import { BLECH, blechFolderList, parseBlechFolderList, classify } from "../src/protocol.mjs";
import { simPort } from "./helpers.mjs";

// The firmware files of the boot menu over USB (src/usb-update.mjs) against the simulation (src/device.mjs bootCommand), which follows the
// firmware's (tools/patch/blech_sysex.py boot_code, checked in the emulator by sysex_cases.py boot_file_cases).
const FAST = { search: 200, read: 200, ack: 200, pattern: 400, global: 200, info: 100 };
const image = new Uint8Array(0x200100);
const vsb = seed => Uint8Array.from({ length: BLECH.FILE_LIMIT }, (_, i) => (i * 13 + seed) & 0xff);

async function device(card, options = {}) {
  const rig = await simPort({ bytes: image, blech: true, card, ...options });
  const session = new DeviceSession({ port: rig.port, known: [], timeouts: FAST });
  await session.connect();
  return { ...rig, session };
}

test("a name typed by the user becomes one the device takes, and SYSTEM never", () => {
  assert.equal(bootFileName("Test Build 2"), "Test-Build-2");
  assert.equal(bootFileName("Grüße"), "Grusse");
  assert.equal(bootFileName("a.b/c"), "abc");
  assert.equal(bootFileName("x".repeat(30)), "x".repeat(BLECH.NAME_MAX));
  assert.equal(bootFileName("system"), null);
  assert.equal(bootFileName("  "), null);
});

test("a firmware goes onto the card beside SYSTEM.VSB, is listed and deleted again; SYSTEM.VSB stays", async () => {
  const system = vsb(1);
  const card = new Map([["SYSTEM.VSB", system], ["ORIGINAL.BIN", vsb(2)]]);
  const { session } = await device(card);
  const seen = [];
  const file = await storeBootFile(session, "Test-A", vsb(3), (done, total) => seen.push([done, total]));
  assert.equal(file, "Test-A.VSB");
  assert.deepEqual(card.get("Test-A.VSB"), vsb(3));
  assert.deepEqual(seen.at(-1), [BLECH.FILE_LIMIT, BLECH.FILE_LIMIT]);
  assert.deepEqual(await listBootFiles(session), [
    { file: "SYSTEM.VSB", name: null, size: BLECH.FILE_LIMIT, system: true },
    { file: "Test-A.VSB", name: "Test-A", size: BLECH.FILE_LIMIT, system: false },
  ]);
  await deleteBootFile(session, "Test-A");
  assert.equal(card.has("Test-A.VSB"), false);
  assert.deepEqual(card.get("SYSTEM.VSB"), system);
  await assert.rejects(deleteBootFile(session, "SYSTEM"), e => e.text?.key === "usbboot.badName");
  await assert.rejects(storeBootFile(session, "SYSTEM", vsb(4)), e => e.text?.key === "usbboot.badName");
  await assert.rejects(storeBootFile(session, "Short", new Uint8Array(1000)), e => e.text?.key === "usbboot.notVsb");
});

test("a BLECHTRIBE from before the firmware files says so instead of writing", async () => {
  const card = new Map([["SYSTEM.VSB", vsb(1)]]);
  const { session } = await device(card, { bootFiles: false });
  await assert.rejects(listBootFiles(session), e => e.text?.key === "usbboot.tooOld");
  await assert.rejects(storeBootFile(session, "Test-A", vsb(3)), e => e.text?.key === "usbboot.tooOld");
  assert.equal(card.has("Test-A.VSB"), false);
});

test("FOLDER LIST: one entry per answer, null past the end, its reply kind", () => {
  const msg = blechFolderList(3, 2);
  assert.equal(msg[6], BLECH.FOLDER_LIST);
  const words = (...w) => w.flatMap(v => [v & 0xff, (v >>> 8) & 0xff, (v >>> 16) & 0xff, v >>> 24]);
  const pack = raw => { const out = []; for (let i = 0; i < raw.length; i += 7) { const g = raw.slice(i, i + 7); out.push(g.reduce((h, b, k) => h | ((b >> 7) << k), 0), ...g.map(b => b & 0x7f)); } return out; };
  const answer = (...body) => Uint8Array.from([0xf0, 0x42, 0x33, 0x00, 0x01, 0x24, BLECH.R_FOLDER_LIST, ...pack(body), 0xf7]);
  const name = Array.from("Test-A.VSB", c => c.charCodeAt(0));
  const ok = answer(...words(0, 2, 1234, 0x20), ...name, ...new Array(BLECH.LIST_NAME - name.length).fill(0));
  assert.equal(classify(ok, 3), "blech-folder-list");
  assert.deepEqual(parseBlechFolderList(ok, 3), { name: "Test-A.VSB", size: 1234, folder: false });
  assert.equal(parseBlechFolderList(answer(...words(BLECH.STATUS.RANGE, 9, 0, 0), ...new Array(BLECH.LIST_NAME).fill(0)), 3), null);
  assert.throws(() => parseBlechFolderList(answer(...words(BLECH.STATUS.FILE, 0, 0, 5), ...new Array(BLECH.LIST_NAME).fill(0)), 3), e => e.code === 5);
});
