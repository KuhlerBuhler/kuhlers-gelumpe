/**
 * The sample files a sound can go to: the one the connected Electribe reads over USB, the one on a card in the computer or
 * phone, and the one on the emulator's card. The Samples page and the editor read and write them here.
 */
import { CardPath, plainName } from "../../src/card-files.mjs";
import { crc32 } from "../../src/protocol.mjs";
import { audioKey } from "../../src/sample-catalog.mjs";
import { HEADER, applyPlan, emptySampleFile, parseSampleFile } from "../../src/sample-file.mjs";
import { deviceSampleCrc, discardTemp, finishTemp, inspectTemp, needsCompaction, readDeviceEntry, readDeviceSamples, writeDeviceChange } from "../../src/usb-sample-file.mjs";
import { t } from "./i18n.mjs";
import { EmulatorCard } from "./emulator-card.mjs";
import { MountedCard, cardUsable, makeCardFolder, readCardFile, readFolder, topOf, writeCardFile } from "./mounted-card.mjs";
import { findCards } from "./target.mjs";

/** The sample file BLECH reads, on every card. */
const FILE = CardPath.of("KORG/blechtribe/Sample/e2sSample.all");
/** Where the Electribe looks for pattern files to import. */
const PATTERNS = CardPath.of("KORG/blechtribe/Patterns");
/** The bytes of an entry before its audio, as the firmware lays it out. */
export const ENTRY_HEAD = 44;
/** The blue Electribe 2 (model byte 0x23 in the search reply) loads less of the same file than the red (blueLoad). */
export const BLUE_MODEL = 0x23;
const nameless = name => name.toLowerCase();

/** Reads the list from the Electribe. A temp file of an interrupted swap is dealt with first. */
export async function openDeviceSamples(session, step, toast) {
  let got = await readDeviceSamples(session, (done, total) => step(t("sampleset.device.readStep", { done, total }), done, total));
  if (!got.temp) return got;
  const state = await inspectTemp(session);
  if (state === "finished") {
    const yes = await window.ui?.confirm({ title: t("sampleset.temp.finished.title"), text: t("sampleset.temp.finished.text"), confirmLabel: t("sampleset.temp.finished.confirm") });
    if (yes) {
      await finishTemp(session, q => step(q.phase, q.done, q.total));
      toast(t("sampleset.temp.finishedDone", { restart: t("sampleset.restart") }), "ok");
      got = await readDeviceSamples(session);
    } else toast(t("sampleset.temp.kept"), "info");
  } else if (state === "broken") {
    const yes = await window.ui?.confirm({ title: t("sampleset.temp.broken.title"), text: t("sampleset.temp.broken.text"), confirmLabel: t("sampleset.temp.broken.confirm"), danger: true });
    if (yes) await discardTemp(session);
  }
  return got;
}

/** Writes a change over USB; the device checks what arrived on its card. */
export const writeDeviceSamples = (session, parsed, plan, step) => writeDeviceChange(session, parsed, plan, q => step(q.phase, q.done, q.total));

/**
 * One sample file to write to.
 * `open(step)` reads what is in it, as `{ header, parsed }`; `write(state, plan, step)` changes it, checks the result and gives the new state;
 * `slow(state, plan)` says whether the Electribe has to build the file anew for it. `whole(state, { step, signal, audio })` is the file with its audio, of which
 * `blue` is null for a card in the reader, which does not say whose it is. `audio` (knownAudio of the catalogs) knows some; `crc(state, sample)` is the checksum of one entry. `patterns(name, bytes, step)` puts a pattern file into the
 * folder the Electribe imports from, null where that is not possible.
 * @typedef {{ kind: "device"|"card"|"emulator", name: string, root: string|null, blue: boolean|null, open: Function, write: Function, slow: Function, whole: Function, crc: Function, patterns: Function|null, reserve: () => () => void }} SamplePlace
 */

/** The sample file of the Electribe. Audio that is on this computer already is not sent over the cable again, its checksum says that it is the same. */
async function wholeFromDevice(session, { header, parsed }, { step, signal, audio }) {
  const out = new Uint8Array(Math.max(parsed.size, HEADER));
  out.set(header.subarray(0, HEADER));
  for (const [i, s] of parsed.samples.entries()) {
    step(s.name, i, parsed.samples.length);
    const read = async (from, length) => { if (length > 0) out.set(await readDeviceEntry(session, { offset: s.offset + from, length }, undefined, signal), s.offset + from); };
    const shape = { size: s.dataSize, channels: s.channels, rate: s.rate };
    let raw = null;
    if (!s.problem && s.bits === 16 && audio.has(audioKey({ crc: 0, ...shape }))) {
      raw = await audio.get(audioKey({ crc: await deviceSampleCrc(session, { offset: s.offset + ENTRY_HEAD, length: s.dataSize }), ...shape }));
    }
    if (!raw) { await read(0, s.length); continue; }
    await read(0, ENTRY_HEAD);
    out.set(raw, s.offset + ENTRY_HEAD);
    await read(ENTRY_HEAD + raw.length, s.length - ENTRY_HEAD - raw.length);
  }
  return out;
}

/** @returns {SamplePlace} */
const devicePlace = (session, toast) => ({
  kind: "device",
  name: t("editor.to.device"),
  root: null,
  blue: session.device?.model === BLUE_MODEL,
  reserve: () => session.reserve({ wait: true }),
  open: step => openDeviceSamples(session, step, toast),
  slow: ({ parsed }, plan) => needsCompaction(parsed, plan),
  whole: (state, options) => wholeFromDevice(session, state, options),
  crc: (state, { offset, length }) => deviceSampleCrc(session, { offset, length }),
  patterns: cardUsable(session) ? (name, bytes, step) => putPatterns(session, name, bytes, step) : null,
  async write({ parsed }, plan, step) {
    await writeDeviceSamples(session, parsed, plan, step);
    return readDeviceSamples(session, (done, total) => step(t("sampleset.device.readStep", { done, total }), done, total));
  },
});

/** `file` on the card, or null. Its folders are made when a new card lacks them. */
async function fileOn(card, file, { make = false } = {}) {
  let path = new CardPath();
  for (const name of file.text.split("/")) {
    const row = topOf(card).text && path.text === "" ? { name, folder: true } : (await readFolder(card, path)).find(r => nameless(r.name) === nameless(name));
    if (!row && nameless(name) === nameless(file.name)) return make ? path.named(name) : null;
    if (!row) {
      if (!make) return null;
      await makeCardFolder(card, path, name);
      path = path.named(name);
    } else path = path.entry({ raw: [], ...row });
  }
  return path;
}

async function putPatterns(card, name, bytes, step) {
  const path = await fileOn(card, PATTERNS.named(plainName(name)), { make: true });
  await writeCardFile(card, path, bytes, { replace: true, onProgress: (done, total) => step(name, done, total) });
}

/** @returns {SamplePlace} */
const cardPlace = (card, blue = null) => ({
  kind: card instanceof EmulatorCard ? "emulator" : "card",
  name: card instanceof EmulatorCard ? t("editor.to.emulator") : t("editor.to.card", { name: card.volume }),
  root: card.root,
  blue,
  reserve: () => () => {},
  async open(step) {
    step(t("loop.step.read"), 0, 0);
    const path = await fileOn(card, FILE);
    const header = path ? await readCardFile(card, path) : emptySampleFile();
    return { header, parsed: parseSampleFile(header) };
  },
  slow: () => false,
  whole: async ({ header }) => header,
  crc: async ({ header }, { offset, length }) => crc32(header.subarray(offset, offset + length)),
  patterns: (name, bytes, step) => putPatterns(card, name, bytes, step),
  async write({ header }, plan, step) {
    step(t("sampleset.device.write"), 0, 0);
    const path = await fileOn(card, FILE, { make: true });
    const now = (await readFolder(card, path.up())).find(r => nameless(r.name) === nameless(path.name));
    if (now && now.size !== header.length) throw new Error(t("usbsamples.stale"));
    const out = applyPlan(header, plan);
    await writeCardFile(card, path, out, { replace: true });
    return { header: out, parsed: parseSampleFile(out) };
  },
});

/** What is there now, the Electribe first. `session` is that of an Electribe on a cable, `emulator` gives `{ card, blue }` of the running service. */
export async function samplePlaces({ session, emulator, toast }) {
  const [cards, inside] = await Promise.all([findCards().catch(() => []), emulator().catch(() => null)]);
  return [
    session && devicePlace(session, toast),
    ...cards.map(found => cardPlace(new MountedCard(found))),
    inside?.card && cardPlace(inside.card, inside.blue),
  ].filter(Boolean);
}
