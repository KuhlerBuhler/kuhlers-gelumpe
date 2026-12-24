import { test } from "node:test";
import assert from "node:assert/strict";
import { DeviceSession } from "../src/session.mjs";
import { listDeviceTakes, readDeviceTake, takeInfo, takeName, takeNumber } from "../src/recordings.mjs";
import { folderSource, filesSource, cardSource } from "../site/app/recordings-source.mjs";
import { simPort } from "./helpers.mjs";
import { takeWav } from "./support/take.mjs";

// The takes of the native recording: over USB against the simulation of FILE READ with BLECH.FILE_REC (src/device.mjs, the firmware's own
// is checked in the emulator by sysex_cases.py rec_read_cases), and from a card in the computer.
const FAST = { search: 200, read: 200, ack: 200, pattern: 400, global: 200, info: 100 };

async function connect(takes) {
  const { port, sim } = await simPort({ bytes: new Uint8Array(0x200100), blech: true, card: new Map() });
  sim.takes = takes;
  const session = new DeviceSession({ port, known: [], timeouts: FAST });
  await session.connect();
  return { session, sim };
}

const bytesOf = async blob => new Uint8Array(await blob.arrayBuffer());

test("a take's name and number, other files have none", () => {
  assert.equal(takeName(7), "REC0007.WAV");
  assert.equal(takeNumber("rec0123.wav"), 123);
  for (const name of ["REC0000.WAV", "REC12.WAV", "._REC0001.WAV", "REC0001.WAV.bak"]) assert.equal(takeNumber(name), null, name);
});

test("the length and the channels come from the first 512 bytes and the file size", () => {
  const stereo = takeWav(2, 2);
  assert.deepEqual(takeInfo(stereo.subarray(0, 512), stereo.length), { seconds: 2, channels: 2 });
  const mono = takeWav(3, 1);
  assert.deepEqual(takeInfo(mono.subarray(0, 512), mono.length), { seconds: 3, channels: 1 });
  assert.equal(takeInfo(new Uint8Array(512), 512), null);
});

test("over USB: the newest take first, the one being recorded marked and not opened", async () => {
  const { session } = await connect(new Map([[1, { bytes: takeWav(1, 2) }], [3, { bytes: takeWav(1, 2), busy: true }], [2, { bytes: takeWav(2, 1) }]]));
  const takes = await listDeviceTakes(session);
  assert.deepEqual(takes.map(t => [t.name, t.busy, t.head && takeInfo(t.head, t.size)]), [
    ["REC0003.WAV", true, null], ["REC0002.WAV", false, { seconds: 2, channels: 1 }], ["REC0001.WAV", false, { seconds: 1, channels: 2 }],
  ]);
  await assert.rejects(readDeviceTake(session, takes[0]), /aufgenommen/);
});

test("over USB: a take arrives whole, a block at a time, and a stop ends it", async () => {
  const wav = takeWav(3, 2);
  const { session } = await connect(new Map([[12, { bytes: wav }]]));
  const [take] = await listDeviceTakes(session);
  const seen = [];
  assert.deepEqual(await bytesOf(await readDeviceTake(session, take, done => seen.push(done))), wav);
  assert.equal(seen.at(-1), wav.length);
  assert.ok(seen.length > 10);
  const stop = new AbortController();
  await assert.rejects(readDeviceTake(session, take, done => { if (done) stop.abort(); }, stop.signal), { name: "AbortError" });
  assert.equal((await listDeviceTakes(session)).length, 1);
});

test("over USB: no takes is an empty list, a firmware from before the recording says so", async () => {
  assert.deepEqual(await listDeviceTakes((await connect(new Map())).session), []);
  await assert.rejects(listDeviceTakes((await connect(null)).session), /neueste BLECHTRIBE/);
});

function folder(name, entries) {
  const map = new Map(Object.entries(entries));
  return { kind: "directory", name, entries: async function* () { yield* map; }, removeEntry: async key => { if (!map.delete(key)) throw new Error("gone"); } };
}
const handle = (name, bytes) => ({ kind: "file", name, getFile: async () => new File([bytes], name) });

test("a card's folder: takes are listed, read and deleted, in Recordings or when that folder itself was picked", async () => {
  const wav = takeWav(1, 2);
  const recordings = () => folder("recordings", { "REC0001.WAV": handle("REC0001.WAV", wav), "REC0002.WAV": handle("REC0002.WAV", wav), "notes.txt": handle("notes.txt", wav) });
  for (const root of [folder("ES2", { KORG: folder("KORG", {}), recordings: recordings() }), recordings()]) {
    const source = folderSource(root);
    const takes = await source.list();
    assert.deepEqual(takes.map(t => t.name), ["REC0002.WAV", "REC0001.WAV"]);
    assert.deepEqual(takeInfo(takes[0].head, takes[0].size), { seconds: 1, channels: 2 });
    assert.deepEqual(await bytesOf(await source.read(takes[0])), wav);
    await source.remove(takes[0]);
    assert.deepEqual((await source.list()).map(t => t.name), ["REC0001.WAV"]);
  }
});

test("a card through a folder input can be read, not changed", async () => {
  const at = (path, bytes = takeWav(1, 1)) => Object.defineProperty(new File([bytes], path.split("/").at(-1)), "webkitRelativePath", { value: path });
  const source = filesSource([at("ES2/Recordings/REC0004.WAV"), at("ES2/Backup/REC0005.WAV"), at("ES2/Recordings/old/REC0006.WAV")]);
  assert.deepEqual((await source.list()).map(t => t.name), ["REC0004.WAV"]);
  assert.equal(source.remove, undefined);
});

test("the desktop app finds the card itself and names it in every call", async () => {
  const wav = takeWav(1, 2);
  const asked = [];
  const app = cards => ({ __TAURI__: { core: { invoke: async (name, args) => {
    asked.push([name, args]);
    return { blech_cards: cards, blech_takes: [{ name: "REC0001.WAV", size: wav.length, head: [...wav.subarray(0, 512)] }], blech_take_read: wav.buffer }[name];
  } } } });
  const source = await cardSource(app([{ root: "/Volumes/ES2", volume: "ES2" }]));
  const [take] = await source.list();
  assert.deepEqual(await bytesOf(await source.read(take)), wav);
  await source.remove(take);
  assert.deepEqual(asked.slice(1), [["blech_takes", { root: "/Volumes/ES2" }], ["blech_take_read", { root: "/Volumes/ES2", name: "REC0001.WAV" }], ["blech_take_delete", { root: "/Volumes/ES2", name: "REC0001.WAV" }]]);
  await assert.rejects(cardSource(app([])), /Keine Karte/);
  await assert.rejects(cardSource(app([{ root: "/a", volume: "A" }, { root: "/b", volume: "B" }])), /A, B/);
});
