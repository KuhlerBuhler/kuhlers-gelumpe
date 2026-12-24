import { test } from "node:test";
import assert from "node:assert/strict";
import { DeviceSession } from "../src/session.mjs";
import { BLECH } from "../src/protocol.mjs";
import { SimCard } from "../src/card-sim.mjs";
import { CardPath, cardRole, cardUsable, deleteCard, fatDate, makeCardFolder, nameProblem, plainName, readCardFile, readFolder, readSpace, renameCard, UPLOAD, writeCardFile } from "../src/card-files.mjs";
import { simPort } from "./helpers.mjs";

// The whole card over USB (src/card-files.mjs) against the simulation (src/card-sim.mjs), which answers CARD as the firmware does
// (tools/patch/card_files.py, checked in the emulator by tools/emu/card_file_cases.py).
const FAST = { search: 200, read: 200, ack: 200, pattern: 400, global: 200, info: 100 };
const image = new Uint8Array(0x200100);
const bytes = (n, seed) => Uint8Array.from({ length: n }, (_, i) => (i * 7 + seed + (i >> 8)) & 0xff);
const at = CardPath.of;

async function device(files, options = {}) {
  const card = files && new SimCard(files, options.card);
  const rig = await simPort({ bytes: image, blech: 4096, card: new Map(), cardFiles: card, ...options.device });
  const session = new DeviceSession({ port: rig.port, known: [], timeouts: FAST });
  await session.connect();
  return { ...rig, card, session };
}

const code = async promise => { try { await promise; return null; } catch (e) { return e.code ?? e.text?.key ?? e.message; } };

test("a folder's entries come sorted, with size, kind and date, from more than one answer", async () => {
  const many = Object.fromEntries(Array.from({ length: 400 }, (_, i) => [`Takes/Recording number ${i} of a long evening.wav`, bytes(i % 5, i)]));
  const { session } = await device({ ...many, "Takes/Sub": null, "readme.txt": bytes(5, 1), "KORG/blechtribe/x.txt": bytes(1, 1) });
  assert.equal(cardUsable(session), true);
  const root = await readFolder(session, at(""));
  assert.deepEqual(root.map(r => [r.name, r.size, r.folder]), [["KORG", 0, true], ["Takes", 0, true], ["readme.txt", 5, false]]);
  assert.ok(root[2].when instanceof Date);
  const takes = await readFolder(session, at("Takes"));
  assert.equal(takes.length, 401);
  assert.equal(takes[0].name, "Sub");
  assert.equal(takes[3].name, "Recording number 2 of a long evening.wav");
  assert.equal(await code(readFolder(session, at("Nothing"))), 5);
});

test("a file is read whole in streams, also an empty one", async () => {
  const data = bytes(70001, 3);
  const { session } = await device({ "a/long.wav": data, "empty.bin": new Uint8Array(0) });
  const seen = [];
  assert.deepEqual(await readCardFile(session, at("a/long.wav"), { onProgress: (n, of) => seen.push([n, of]) }), data);
  assert.deepEqual(seen[0], [0, 70001]);
  assert.deepEqual(seen.at(-1), [70001, 70001]);
  assert.equal((await readCardFile(session, at("empty.bin"))).length, 0);
  assert.equal(await code(readCardFile(session, at("no.wav"))), 4);
});

test("a file is written under its name only when it is whole", async () => {
  const old = bytes(9000, 1);
  const { session, card } = await device({ "Sets/a.txt": old });
  const fresh = bytes(20000, 9);
  assert.equal(await code(writeCardFile(session, at("Sets/a.txt"), fresh)), 8, "an existing file needs leave");
  assert.deepEqual(card.get("Sets/a.txt"), old);
  assert.equal(card.get(UPLOAD), undefined, "the upload file is gone after a refusal");
  await writeCardFile(session, at("Sets/a.txt"), fresh, { replace: true, when: new Date(2026, 11, 24, 13, 37, 42) });
  assert.deepEqual(card.get("Sets/a.txt"), fresh);
  assert.deepEqual((await readFolder(session, at("Sets")))[0].when, new Date(2026, 11, 24, 13, 37, 42));
  await writeCardFile(session, at("Sets/empty.txt"), new Uint8Array(0));
  assert.equal(card.get("Sets/empty.txt").length, 0);

  const stop = new AbortController();
  const stopped = writeCardFile(session, at("Sets/a.txt"), old, { replace: true, signal: stop.signal, onProgress: () => stop.abort() });
  await assert.rejects(stopped, { name: "AbortError" });
  assert.deepEqual(card.get("Sets/a.txt"), fresh, "a stopped transfer leaves the file that was there");
  assert.equal(card.get(UPLOAD), undefined);
});

test("a firmware file has to have its size and is read back before it gets its name", async () => {
  const path = at("KORG/blechtribe/System/SYSTEM.VSB");
  const old = bytes(100, 1);
  const { session, card } = await device({ [path.text]: old });
  assert.throws(() => writeCardFile(session, path, bytes(5000, 2), { replace: true }), e => e.text.key === "card.wrongFirmwareSize");
  const whole = bytes(BLECH.FILE_LIMIT, 4);
  const read = card.read.bind(card);
  card.read = (parts, ...rest) => { card.root.get("KORG").dir.get("BLECHTRIBE").dir.get("UPLOAD.TMP").bytes[1234] ^= 1; card.read = read; return read(parts, ...rest); };
  assert.equal(await code(writeCardFile(session, path, whole, { replace: true })), "card.verify");
  assert.deepEqual(card.get(path.text), old, "one wrong byte on the card keeps the old firmware file");
  await writeCardFile(session, path, whole, { replace: true });
  assert.deepEqual(card.get(path.text), whole);
});

test("names are changed, files and empty folders deleted, folders made", async () => {
  const { session, card } = await device({ "Docs/one.txt": bytes(3, 1), "Docs/two.txt": bytes(4, 1), "Docs/Deep/three.txt": bytes(5, 1) });
  assert.equal((await renameCard(session, at("Docs/one.txt"), "ONE.txt")).text, "Docs/ONE.txt");
  assert.equal(await code(renameCard(session, at("Docs/ONE.txt"), "two.TXT")), 8);
  assert.throws(() => renameCard(session, at("Docs/ONE.txt"), "a/b"), e => e.text.key === "card.name.sign");
  assert.equal((await makeCardFolder(session, at("Docs"), "New")).text, "Docs/New");
  assert.equal(await code(makeCardFolder(session, at("Docs"), "new")), 8);
  assert.equal(await code(deleteCard(session, at("Docs/Deep"))), 7, "a folder with something in it stays");
  await deleteCard(session, at("Docs/New"));
  await deleteCard(session, at("Docs/two.txt"));
  await deleteCard(session, at("Docs/two.txt"));
  assert.deepEqual((await readFolder(session, at("Docs"))).map(r => r.name), ["Deep", "ONE.txt"]);
  assert.ok(card.get("Docs/Deep/three.txt"));
});

test("a full card, a running recording and the sample file are refused, and nothing changes", async () => {
  const samples = "KORG/blechtribe/Sample/e2sSample.all";
  const { session, card } = await device({ "a.txt": bytes(3, 1), [samples]: bytes(9, 1) }, { card: { free: 10000 } });
  assert.equal((await readSpace(session)).free, 0);
  assert.equal(await code(writeCardFile(session, at("a.txt"), bytes(20000, 1), { replace: true })), 0x81);
  assert.equal(card.get("a.txt").length, 3);
  await assert.rejects(deleteCard(session, at(samples)), e => e.status === BLECH.STATUS.REFUSED);
  await assert.rejects(renameCard(session, at("KORG"), "K"), e => e.status === BLECH.STATUS.REFUSED);
  card.busy = true;
  await assert.rejects(writeCardFile(session, at("b.txt"), bytes(3, 1)), e => e.status === BLECH.STATUS.BUSY);
  assert.equal((await readFolder(session, at(""))).length, 2);
});

test("a BLECHTRIBE from before the command says so before anything is sent", async () => {
  const { session } = await device(null);
  assert.equal(cardUsable(session), false);
  assert.equal(await code(readFolder(session, at(""))), "card.tooOld");
});

test("an entry the card names in other bytes keeps them in its path", async () => {
  const { session, card } = await device({ "x.txt": bytes(3, 1) });
  card.root.get("X.TXT").raw = [0x93, 0xfa, 0x96, 0x7b];     // 日本
  const [row] = await readFolder(session, at(""));
  assert.equal(row.name, "日本");
  assert.deepEqual(new CardPath().entry(row).bytes, [0x93, 0xfa, 0x96, 0x7b]);
  assert.deepEqual(at("日本 ソ.txt").bytes, [0x93, 0xfa, 0x96, 0x7b, 0x20, 0x83, 0x5c, 0x2e, 0x74, 0x78, 0x74]);
});

test("a name the card cannot hold is told apart, with one it can", () => {
  const key = n => nameProblem(n)?.text.key ?? null;
  assert.equal(key("Take 01 (final).wav"), null);
  assert.equal(key("Grüße.txt"), "card.name.foreign");
  assert.equal(plainName("Grüße \u2013 é*ł.txt"), "Gruesse _ e__.txt");
  assert.equal(key(plainName("Grüße \u2013 é*ł.txt")), null);
  for (const [name, want] of [["", "card.name.empty"], ["..", "card.name.empty"], ["a:b", "card.name.sign"], ["a/b", "card.name.sign"], ["a.", "card.name.edge"], [" a", "card.name.edge"], ["x".repeat(201), "card.name.long"]]) assert.equal(key(name), want, name);
});

test("the files the device lives from are known by their place", () => {
  assert.equal(cardRole("KORG/blechtribe/System/system.vsb"), "firmware");
  assert.equal(cardRole("KORG/blechtribe/Sample/e2sSample.all"), "samples");
  assert.equal(cardRole("KORG/blechtribe/settings.bin"), "device");
  assert.equal(cardRole("KORG/electribe sampler/Sample/e2sSample.all"), null);
  assert.equal(cardRole("Takes/a.wav"), null);
  assert.equal(fatDate(0), null);
});
