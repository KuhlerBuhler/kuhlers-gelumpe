/**
 * The sample files a sound can go to: the one the connected Electribe reads over USB, the one on a card in the computer or
 * phone, and the one on the emulator's card. The Samples page and the editor read and write them here.
 */
import { CardPath } from "../../src/card-files.mjs";
import { ESLI, applyPlan, emptySampleFile, parseSampleFile } from "../../src/sample-file.mjs";
import { deviceSampleCrc, discardTemp, finishTemp, inspectTemp, needsCompaction, readDeviceEntry, readDeviceSamples, writeDeviceChange } from "../../src/usb-sample-file.mjs";
import { t } from "./i18n.mjs";
import { EmulatorCard } from "./emulator-card.mjs";
import { MountedCard, makeCardFolder, readCardFile, readFolder, writeCardFile } from "./mounted-card.mjs";
import { findCards } from "./target.mjs";

/** The sample file BLECH reads, on every card. */
const FILE = CardPath.of("KORG/blechtribe/Sample/e2sSample.all");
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
 * `slow(state, plan)` says whether the Electribe has to build the file anew for it. `entry(state, sample, signal)` is one sample as a WAV; where the audio is
 * far away, `crc` gives its checksum and `record` its values without it.
 * @typedef {{ kind: "device"|"card"|"emulator", name: string, root: string|null, blue: boolean, open: Function, write: Function, slow: Function, entry: Function, crc?: Function, record?: Function, reserve: () => () => void }} SamplePlace
 */

/** @returns {SamplePlace} */
const devicePlace = (session, toast) => ({
  kind: "device",
  name: t("editor.to.device"),
  root: null,
  blue: session.device?.model === BLUE_MODEL,
  reserve: () => session.reserve({ wait: true }),
  open: step => openDeviceSamples(session, step, toast),
  slow: ({ parsed }, plan) => needsCompaction(parsed, plan),
  entry: (state, sample, signal) => readDeviceEntry(session, sample, undefined, signal),
  // An entry the list gives a layout for starts with 44 bytes, its audio follows.
  crc: (state, sample) => deviceSampleCrc(session, { offset: sample.offset + 44, length: sample.dataSize }),
  record: (state, sample, signal) => sample.record && readDeviceEntry(session, { offset: sample.offset + sample.record.at, length: ESLI }, undefined, signal),
  async write({ parsed }, plan, step) {
    await writeDeviceSamples(session, parsed, plan, step);
    return readDeviceSamples(session, (done, total) => step(t("sampleset.device.readStep", { done, total }), done, total));
  },
});

/** The file on the card, or null. Its folders are made when a new card lacks them. */
async function fileOn(card, { make = false } = {}) {
  let path = new CardPath();
  for (const name of FILE.text.split("/")) {
    const row = card.top.text && path.text === "" ? { name, folder: true } : (await readFolder(card, path)).find(r => nameless(r.name) === nameless(name));
    if (!row && nameless(name) === nameless(FILE.name)) return make ? path.named(name) : null;
    if (!row) {
      if (!make) return null;
      await makeCardFolder(card, path, name);
      path = path.named(name);
    } else path = path.entry({ raw: [], ...row });
  }
  return path;
}

/** @returns {SamplePlace} */
const cardPlace = (card, blue = false) => ({
  kind: card instanceof EmulatorCard ? "emulator" : "card",
  name: card instanceof EmulatorCard ? t("editor.to.emulator") : t("editor.to.card", { name: card.volume }),
  root: card.root,
  blue,
  reserve: () => () => {},
  async open(step) {
    step(t("loop.step.read"), 0, 0);
    const path = await fileOn(card);
    const header = path ? await readCardFile(card, path) : emptySampleFile();
    return { header, parsed: parseSampleFile(header) };
  },
  slow: () => false,
  entry: async ({ header }, { offset, length }) => header.slice(offset, offset + length),
  async write({ header }, plan, step) {
    step(t("sampleset.device.write"), 0, 0);
    const path = await fileOn(card, { make: true });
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
