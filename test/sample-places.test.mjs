import { test, beforeEach, afterEach } from "node:test";
import assert from "node:assert/strict";
import { samplePlaces } from "../site/app/sample-places.mjs";
import { applyPlan, HEADER, parseSampleFile } from "../src/sample-file.mjs";
import { itemFromWav, sampleEdits } from "../src/sample-edits.mjs";
import { wav, file } from "./support/sample-file.mjs";

// A card in the computer as the app's commands show it (src-tauri/src/card_folder.rs): folders by path, files with their bytes.
let folders;
let files;
let damage;
beforeEach(() => {
  folders = new Set([""]);
  files = new Map();
  damage = false;
  const parent = path => path.split("/").slice(0, -1).join("/");
  const name = path => path.split("/").at(-1);
  const commands = {
    blech_cards: () => [{ root: "/Volumes/SD", volume: "SD" }],
    card_folder_list: ({ path }) => {
      if (!folders.has(path)) throw new Error(`no folder ${path}`);
      return [
        ...[...folders].filter(f => f && parent(f) === path).map(f => ({ name: name(f), folder: true, size: 0 })),
        ...[...files].filter(([f]) => parent(f) === path).map(([f, bytes]) => ({ name: name(f), folder: false, size: bytes.length })),
      ];
    },
    card_folder_make: ({ path }) => { assert.ok(folders.has(parent(path)), path); folders.add(path); },
    card_file_read: ({ path }) => files.get(path),
    card_file_write: (bytes, { headers }) => {
      const path = decodeURIComponent(headers["x-card-path"]);
      assert.ok(folders.has(parent(path)), path);
      const there = Uint8Array.from(bytes);
      if (damage) there[there.length - 1] ^= 1;
      files.set(path, there);
    },
  };
  globalThis.__TAURI__ = { core: { invoke: async (command, args, options) => commands[command](args, options) } };
});
afterEach(() => { delete globalThis.__TAURI__; });

const PATH = "KORG/blechtribe/Sample/e2sSample.all";
const step = () => {};
const card = async () => (await samplePlaces({ session: null, emulator: async () => null, toast: assert.fail }))[0];
const put = (state, slot, name) => {
  const edits = sampleEdits(state.header, state.parsed);
  edits.put([itemFromWav(wav({ frames: 300 }), slot, name)]);
  return edits.plan();
};
function hold(path, bytes) {
  const parts = path.split("/");
  for (let i = 1; i < parts.length; i++) folders.add(parts.slice(0, i).join("/"));
  files.set(path, bytes);
}

test("an empty card gets the folders and the sample file with the sound", async () => {
  const place = await card();
  const state = await place.open(step);
  const now = await place.write(state, put(state, 500, "Neu"), step);
  assert.deepEqual([...files.keys()], [PATH]);
  assert.deepEqual(parseSampleFile(files.get(PATH)).samples.map(s => [s.slot, s.name]), [[500, "Neu"]]);
  assert.deepEqual(now.parsed.samples.map(s => s.name), ["Neu"]);
});

test("a sound goes behind the samples that are there, or takes the place of one; the others stay bit for bit", async () => {
  const old = file({ 500: "Kick", 501: "Snare", 502: "Hat" });
  // The card's own spelling of the folders is kept.
  hold(PATH.replace("Sample/", "SAMPLE/"), old);
  const place = await card();
  let state = await place.open(step);
  const plan = put(state, 503, "Clap");
  state = await place.write(state, plan, step);
  const [path] = files.keys();
  assert.equal(files.size, 1);
  assert.deepEqual(files.get(path), applyPlan(old, plan));
  assert.deepEqual(files.get(path).subarray(HEADER, old.length), old.subarray(HEADER));
  const entry = (bytes, slot) => { const s = parseSampleFile(bytes).samples.find(x => x.slot === slot); return bytes.slice(s.offset, s.offset + s.length); };
  const before = files.get(path);
  await place.write(state, put(state, 501, "Rim"), step);
  const after = files.get(path);
  assert.deepEqual(parseSampleFile(after).samples.map(s => [s.slot, s.name]), [[500, "Kick"], [501, "Rim"], [502, "Hat"], [503, "Clap"]]);
  for (const slot of [500, 502, 503]) assert.deepEqual(entry(after, slot), entry(before, slot), `slot ${slot}`);
});

test("a file that came out differently on the card is an error, not a saved sound", async () => {
  hold(PATH, file({ 500: "Kick" }));
  const place = await card();
  const state = await place.open(step);
  damage = true;
  await assert.rejects(place.write(state, put(state, 501, "Neu"), step));
});

test("a file that changed since it was read is left alone", async () => {
  hold(PATH, file({ 500: "Kick" }));
  const place = await card();
  const state = await place.open(step);
  const newer = file({ 500: "Kick", 501: "Von woanders" });
  files.set(PATH, newer);
  await assert.rejects(place.write(state, put(state, 501, "Neu"), step), /inzwischen geändert/);
  assert.deepEqual(files.get(PATH), newer);
});
