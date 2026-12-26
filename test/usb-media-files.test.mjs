import { test } from "node:test";
import assert from "node:assert/strict";
import { DeviceSession } from "../src/session.mjs";
import { mediaFileParts, mediaOverUsb, splashFileName, storeMediaFile } from "../src/usb-update.mjs";
import { BLECH, blechFolderList } from "../src/protocol.mjs";
import { simPort } from "./helpers.mjs";

// Start images and loading animations over USB (src/usb-update.mjs) against the simulation (src/device.mjs mediaBegin), which follows the
// firmware's (tools/patch/blech_sysex.py media_name, checked in the emulator by sysex_cases.py media_file_cases).
const FAST = { search: 200, read: 200, ack: 200, pattern: 400, global: 200, info: 100 };
const image = new Uint8Array(0x200100);
const bytes = (n, seed) => Uint8Array.from({ length: n }, (_, i) => (i * 7 + seed) & 0xff);

async function device(card, options = {}) {
  const rig = await simPort({ bytes: image, blech: true, card, ...options });
  const session = new DeviceSession({ port: rig.port, known: [], timeouts: FAST });
  await session.connect();
  return { ...rig, session };
}

test("only a plain name with .bmp or .blla is a file of the Media folder", () => {
  assert.deepEqual(mediaFileParts("splash.bmp"), { name: "splash", blla: false });
  assert.deepEqual(mediaFileParts("loading.BLLA"), { name: "loading", blla: true });
  for (const bad of ["SYSTEM.VSB", "../splash.bmp", "a.b.bmp", "splash", ".bmp", `${"x".repeat(17)}.bmp`, "e2sSample.all"]) assert.equal(mediaFileParts(bad), null, bad);
});

test("a start image is named after its picture, as the device takes a Media file, and never splash.bmp", () => {
  assert.equal(splashFileName("BLECHTRIBE"), "BLECHTRIBE.bmp");
  assert.equal(splashFileName("hardtekk"), "hardtekk.bmp");
  assert.equal(splashFileName("Rules for Terror"), "Rules-for-Terror.bmp");
  assert.equal(splashFileName("Blechy winkt"), "Blechy-winkt.bmp");
  assert.equal(splashFileName("Grüße"), "Grusse.bmp");
  assert.equal(splashFileName("blechtribe EMX/ESX"), "blechtribe-EMXES.bmp");
  assert.equal(splashFileName("x".repeat(30)), `${"x".repeat(BLECH.NAME_MAX)}.bmp`);
  assert.equal(splashFileName("splash"), "splash-1.bmp");
  assert.equal(splashFileName("SPLASH"), "SPLASH-1.bmp");
  assert.equal(splashFileName("  "), "picture.bmp");
  assert.equal(splashFileName("日本"), "picture.bmp");
  assert.equal(splashFileName(undefined), "picture.bmp");
  for (const title of ["BLECHTRIBE", "splash", "x".repeat(30), "日本", "a.b/c d"]) assert.ok(mediaFileParts(splashFileName(title)), title);
});

test("the start image and the loading animation go into Media, the folder is made, nothing else of the card changes", async () => {
  const system = bytes(3000, 1);
  const sample = bytes(5000, 2);
  const card = new Map([["SYSTEM.VSB", system], ["e2sSample.all", sample]]);
  const { session } = await device(card);
  assert.equal(mediaOverUsb(session, "splash.bmp"), true);
  assert.equal(mediaOverUsb(session, "loading.blla"), true);
  const splash = bytes(1086, 3);
  const anim = bytes(BLECH.MEDIA_LIMIT, 4);
  assert.equal(await storeMediaFile(session, "splash.bmp", splash), "splash.bmp");
  assert.equal(await storeMediaFile(session, "loading.blla", anim), "loading.blla");
  assert.deepEqual(card.get("Media/splash.bmp"), splash);
  assert.deepEqual(card.get("Media/loading.blla"), anim);
  assert.deepEqual(card.get("SYSTEM.VSB"), system);
  assert.deepEqual(card.get("e2sSample.all"), sample);
  const rows = await session.sender.folderList(session.device.model, 16, BLECH.LIST_MEDIA);
  assert.deepEqual(rows.filter(r => !r.folder).map(r => [r.name, r.size]), [["splash.bmp", 1086], ["loading.blla", BLECH.MEDIA_LIMIT]]);
  await session.sender.mediaFileDelete("loading", true, session.device.model);
  assert.equal(card.has("Media/loading.blla"), false);
  await assert.rejects(storeMediaFile(session, "loading.blla", bytes(BLECH.MEDIA_LIMIT + 1, 5)), RangeError);
  await assert.rejects(storeMediaFile(session, "SYSTEM.VSB", bytes(10, 5)), RangeError);
});

test("FOLDER LIST asks for Media with its second word", () => {
  const plain = blechFolderList(3, 2);
  const media = blechFolderList(3, 2, undefined, BLECH.LIST_MEDIA);
  assert.equal(plain[6], BLECH.FOLDER_LIST);
  assert.notDeepEqual(plain, media);
});

test("a BLECHTRIBE from before the Media files shows no USB way and writes nothing", async () => {
  const card = new Map([["SYSTEM.VSB", bytes(100, 1)]]);
  const { session } = await device(card, { mediaFiles: false });
  assert.equal(mediaOverUsb(session, "splash.bmp"), false);
  await assert.rejects(storeMediaFile(session, "splash.bmp", bytes(1086, 3)), e => e.text?.key === "usbmedia.tooOld");
  assert.equal([...card.keys()].some(k => k.startsWith("Media/")), false);
});

test("the blue Electribe 2 with the loading animation is offered loading.blla and takes it", async () => {
  const withAnim = new Uint8Array(0x200100);
  withAnim.set([0x00, 0x00, 0x00, 0xea], 0x1d8100);     // 0xC01D8000: the bar section's first word, a branch
  const card = new Map([["SYSTEM.VSB", bytes(100, 1)]]);
  const { session } = await device(card, { model: 0x23, bytes: withAnim });
  assert.equal(session.device.loadingAnim, true);
  assert.equal(mediaOverUsb(session, "loading.blla"), true);
  await storeMediaFile(session, "loading.blla", bytes(2000, 6));
  assert.deepEqual(card.get("Media/loading.blla"), bytes(2000, 6));
});

test("a blue Electribe 2 without the loading animation takes the start image but is offered no loading animation", async () => {
  const card = new Map([["SYSTEM.VSB", bytes(100, 1)]]);
  const { session } = await device(card, { model: 0x23 });
  assert.equal(mediaOverUsb(session, "splash.bmp"), true);
  assert.equal(mediaOverUsb(session, "loading.blla"), false);
  await storeMediaFile(session, "splash.bmp", bytes(1086, 3));
  assert.deepEqual(card.get("Media/splash.bmp"), bytes(1086, 3));
  await session.sender.mediaFileDelete("splash", false, session.device.model);
  assert.deepEqual(card.get("Media/splash.bmp"), new Uint8Array(0), "its card code has no delete: the file is left empty");
});
