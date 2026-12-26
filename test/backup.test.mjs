import { test } from "node:test";
import assert from "node:assert/strict";
import { DeviceSession } from "../src/session.mjs";
import { SAMPLE_FILE } from "../src/device.mjs";
import { SimCard } from "../src/card-sim.mjs";
import { PatternFile, BLOCK_SIZE } from "../src/pattern.mjs";
import { parseSampleFile } from "../src/sample-file.mjs";
import { unzipEntries } from "../src/zip.mjs";
import { render } from "../src/text.mjs";
import { backupFile, backupZip, cardExports, readPatterns, readSamples } from "../src/backup.mjs";
import { simPort } from "./helpers.mjs";
import { file } from "./support/sample-file.mjs";

// The backup (src/backup.mjs) against the simulated device: the patterns with Korg's request for a stored one, the samples from the card.
const FAST = { search: 200, read: 200, ack: 200, pattern: 400, global: 200, info: 100, quiet: 1 };

const pattern = name => {
  const b = new Uint8Array(BLOCK_SIZE);
  for (const [at, s] of [[0, "PTST"], [0x10, name], [15356, "PTED"]]) [...s].forEach((c, i) => { b[at + i] = c.charCodeAt(0); });
  return b;
};

async function device(options = {}) {
  const rig = await simPort({ bytes: new Uint8Array(0x200100), blech: true, card: new Map(), cardFiles: new SimCard(), ...options });
  for (const n of [0, 127, 128, 249]) rig.sim.bank.set(n, pattern(`P${n + 1}`));
  const session = new DeviceSession({ port: rig.port, known: [], timeouts: FAST });
  await session.connect();
  return { ...rig, session };
}

for (const [colour, model, name, id] of [["red", 0x24, "electribe_sampler_allpattern.e2sallpat", "e2sampler"], ["blue", 0x23, "electribe_allpattern.e2allpat", "electribe"]]) {
  test(`${colour}: the patterns make the file EXPORT ALL PATTERN writes`, async () => {
    const { session, sim } = await device({ model });
    const steps = [];
    const got = await readPatterns(session, { onProgress: (n, total) => steps.push([n, total]) });
    assert.equal(got.name, name);
    assert.equal(got.count, 250);
    assert.equal(got.bytes.length, 0x10100 + 250 * BLOCK_SIZE);
    const head = got.bytes.subarray(0, 0x10100);
    assert.equal(String.fromCharCode(...head.subarray(0, 4), ...head.subarray(0x10, 0x19)), `KORG${id}`);
    assert.deepEqual([...head.subarray(0x20, 0x26)], [1, 0, 0, 0, 0xff, 0xff]);
    assert.deepEqual([...head.subarray(0x100, 0x200)], [...sim.global], "the global settings lie behind the header");
    assert.ok(head.subarray(0x200).every(b => b === 0xff));
    const parsed = PatternFile.parse(got.bytes, { blue: true });
    assert.deepEqual([1, 128, 129, 250].map(n => parsed.name(n)), ["P1", "P128", "P129", "P250"]);
    assert.deepEqual(steps.at(-1), [250, 250]);
    assert.deepEqual(sim.faults, []);
  });
}

test("Korg's firmware without BLECHTRIBE gives its patterns, and the samples say why they are missing", async () => {
  const { session } = await device({ blech: false, hacktribe: false });
  assert.equal((await readPatterns(session)).count, 250);
  const { file: none, why } = await readSamples(session);
  assert.equal(none, undefined);
  assert.match(render(why), /Mit dieser Firmware/);
});

test("a running sequencer is waited for: the reading goes on where it was", async () => {
  const { session, sim } = await device();
  const waits = [];
  const got = await readPatterns(session, {
    onProgress: n => { if (n === 5) sim.playing = true; },
    onWait: waiting => { if (waits.at(-1) !== waiting) waits.push(waiting); if (waiting) sim.playing = false; },
  });
  assert.deepEqual(waits, [false, true, false]);
  assert.equal(PatternFile.parse(got.bytes).name(250), "P250");
});

test("a stop while it waits, a damaged pattern and a pulled cable end the reading", async () => {
  const { session, sim } = await device();
  sim.playing = true;
  const stop = new AbortController();
  await assert.rejects(readPatterns(session, { signal: stop.signal, onWait: () => stop.abort() }), { name: "AbortError" });
  sim.playing = false;
  sim.bank.set(3, new Uint8Array(BLOCK_SIZE));
  await assert.rejects(readPatterns(session), e => e.text.key === "backups.broken" && e.text.vars.n === 4);
  await assert.rejects(readPatterns(session, { onProgress: n => { if (n === 2) session.lost(); } }), e => e.kind === "disconnected");
});

test("the sample file comes from the card; before the whole card came over USB it is as old as the last export", async () => {
  const bytes = file({ 500: "Kick", 501: "Snare" });
  const { session } = await device({ card: new Map([[SAMPLE_FILE, bytes]]) });
  const got = await readSamples(session);
  assert.deepEqual([got.file.name, got.file.count, got.exported], ["e2sSample.all", 2, false]);
  assert.deepEqual(got.file.bytes, bytes);
  const old = await device({ card: new Map([[SAMPLE_FILE, bytes]]), cardFiles: null });
  assert.equal((await readSamples(old.session)).exported, true);
});

test("no sample file, a damaged one and a card error are a reason, a pulled cable is an error", async () => {
  const why = async card => render((await readSamples((await device({ card })).session)).why);
  assert.match(await why(new Map()), /liegt keine Sample-Datei/);
  assert.match(await why(new Map([[SAMPLE_FILE, new Uint8Array(0x2000)]])), /^Samples sind nicht dabei: /);
  assert.match(await why(Object.assign(new Map(), { errors: { [SAMPLE_FILE]: 3 } })), /^Samples sind nicht dabei: /);
  const { session } = await device({ card: new Map([[SAMPLE_FILE, file({ 500: "Kick" })]]) });
  await assert.rejects(readSamples(session, { onProgress: () => session.lost() }), e => e.kind === "disconnected");
});

test("a file is known by what it holds, red and blue, and anything else is refused by name", () => {
  const all = blue => PatternFile.build(new Uint8Array(256), [pattern("A"), pattern("B")], { blue }).toBytes();
  for (const blue of [false, true]) {
    const { kind, count } = backupFile("x", all(blue));
    assert.deepEqual([kind, count], ["patterns", 2]);
  }
  assert.throws(() => PatternFile.parse(all(true)), "the pattern page takes the red's files only");
  assert.equal(backupFile("e2sSample alt.all", file({ 500: "Kick" })).kind, "samples");
  assert.throws(() => backupFile("song.wav", new Uint8Array(500)), /song\.wav ist keine/);
});

test("from a card the newest place wins: Patterns/ before the folder, blechtribe before the older firmwares", () => {
  const P = "KORG/blechtribe/Patterns/all.e2sallpat";
  const old = "KORG/blechtribe/all.e2sallpat";
  const ht = ["KORG/hacktribe/all.e2sallpat", "KORG/hacktribe/Sample/e2sSample.all"];
  const S = "KORG/BLECHTRIBE/SAMPLE/E2SSAMPLE.ALL";
  assert.deepEqual(cardExports([old, ...ht, P, S]), [P, S]);
  assert.deepEqual(cardExports([...ht, old]), [old, ht[1]]);
  assert.deepEqual(cardExports(["KORG/electribe/electribe_allpattern.e2allpat"]), ["KORG/electribe/electribe_allpattern.e2allpat"]);
  assert.deepEqual(cardExports(["KORG/blechtribe/Patterns/001.e2spat"]), []);
});

test("the zip has the date in its name and both files side by side", async () => {
  const { name, bytes } = backupZip([{ name: "a.e2sallpat", bytes: pattern("A") }, { name: "e2sSample.all", bytes: file({ 500: "Kick" }) }], new Date(2026, 11, 5, 9, 7));
  assert.equal(name, "GELUMPE-Backup-2026-12-05-09-07.zip");
  const back = await unzipEntries(bytes, () => true);
  assert.deepEqual(back.map(f => f.name), ["a.e2sallpat", "e2sSample.all"]);
  assert.equal(parseSampleFile(back[1].bytes).samples[0].name, "Kick");
});
