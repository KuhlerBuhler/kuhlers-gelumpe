/**
 * A backup of what the user made on an Electribe: all 250 patterns and the sample file, in one zip with the date in its name. It comes
 * from the connected device, from a card in the computer, or from files the user picks.
 *
 * From the device it only reads. The patterns come one by one with Korg's own request for a stored pattern, which every firmware of
 * both colours answers, and make the file EXPORT ALL PATTERN writes (docs/hintergrund/korg-sysex.md). The sample file lies on the card:
 * since FLAG_CARD the firmware saves every change to a sample there itself, before that it is as old as the last EXPORT ALL SAMPLE.
 */
import { BLECH } from "./protocol.mjs";
import { PATTERN_FILE } from "./map/address.mjs";
import { PatternFile, frameProblem } from "./pattern.mjs";
import { plan } from "./plan.mjs";
import { parseSampleFile } from "./sample-file.mjs";
import { downloadDeviceSamples } from "./usb-sample-file.mjs";
import { zipFiles } from "./zip.mjs";
import { text, TextError } from "./text.mjs";

const BLUE_MODEL = 0x23;
/** The names the firmware gives its exports, red and blue. */
const PATTERNS = ["electribe_sampler_allpattern.e2sallpat", "electribe_allpattern.e2allpat"];
const SAMPLES = "e2sSample.all";
/** An answer to another pattern than the asked one is a late one; more of them in a row than this is a fault. */
const STALE_MAX = 3;

const patterns = (name, bytes, count) => ({ kind: "patterns", name, bytes, count });
const samples = (name, bytes, count) => ({ kind: "samples", name, bytes, count });

/** The answer to one read of plan(); an error is thrown. */
async function fetchFrom({ sender, device: { channel, model } }, edit) {
  const run = await sender.run(plan(edit, { channel, model }));
  if (!run.ok) throw run.error;
  return run.results[0].value;
}

/**
 * Every stored pattern of the device as the file of EXPORT ALL PATTERN. A running sequencer leaves the request without an answer while
 * the global settings still come: `onWait(true)` is called then, and the reading goes on by itself once the sequencer stands.
 */
export function readPatterns(session, { onProgress = () => {}, onWait = () => {}, signal } = {}) {
  return session.exclusive(async () => {
    const globals = await fetchFrom(session, { kind: "globalFetch" });
    const blocks = [];
    let stale = 0;
    onProgress(0, PATTERN_FILE.count);
    while (blocks.length < PATTERN_FILE.count) {
      signal?.throwIfAborted();
      let got;
      try { got = await fetchFrom(session, { kind: "storedPatternFetch", n: blocks.length }); }
      catch (e) {
        if (e.kind !== "timeout") throw e;
        await fetchFrom(session, { kind: "globalFetch" });         // throws when the device is gone
        onWait(true);
        continue;
      }
      onWait(false);
      if (got.number !== blocks.length && ++stale <= STALE_MAX) continue;
      if (got.number !== blocks.length || frameProblem(got.block)) throw new TextError("backups.broken", { n: blocks.length + 1 });
      stale = 0;
      blocks.push(got.block);
      onProgress(blocks.length, PATTERN_FILE.count);
    }
    const blue = session.device.model === BLUE_MODEL;
    return patterns(PATTERNS[Number(blue)], PatternFile.build(globals, blocks, { blue }).toBytes(), blocks.length);
  });
}

/**
 * The sample file of the device's card as `{ file }`, or `{ why }`, a text, when there is none to have. `exported` says that the file is
 * as old as the last export. A line that breaks is thrown; a damaged file or a card error is a reason, so the patterns are saved all the same.
 */
export async function readSamples(session, { onProgress, signal } = {}) {
  const flags = session.device?.blech?.flags ?? 0;
  if (!(flags & BLECH.FLAG_SAMPLE)) return { why: text("backups.samples.firmware") };
  try {
    const got = await downloadDeviceSamples(session, onProgress, signal);
    if (!got) return { why: text("backups.samples.none") };
    return { file: samples(SAMPLES, got.bytes, got.parsed.samples.length), exported: !(flags & BLECH.FLAG_CARD) };
  } catch (e) {
    if (signal?.aborted || session.sender.disconnected || ["timeout", "send"].includes(e.kind)) throw e;
    return { why: text("backups.samples.failed", { error: e.text ?? e.message }) };
  }
}

/** A picked file, or one from the card, by what it holds and not by its name; throws when it is no export of an Electribe. */
export function backupFile(name, bytes) {
  try { return patterns(name, bytes, PatternFile.parse(bytes, { blue: true }).count); } catch { /* the sample file is tried next */ }
  try { return samples(name, bytes, parseSampleFile(bytes).samples.length); }
  catch { throw new TextError("backups.notBackup", { name }); }
}

/** The firmwares' folders below KORG/, the one BLECHTRIBE uses first. */
const FOLDERS = ["blechtribe", "hacktribe", "electribe sampler", "electribe"];

/**
 * Which of a card's `paths` ("KORG/...") go into the backup: the pattern exports of the first folder that has any, where Patterns/ goes
 * before the folder itself (older exports lie there), and the sample file of the first folder that has one.
 */
export function cardExports(paths) {
  const first = (ends, places) => {
    for (const folder of FOLDERS) {
      for (const place of places) {
        const dir = `korg/${folder}/${place}`;
        const found = paths.filter(p => p.toLowerCase().startsWith(dir) && ends.test(p.slice(dir.length)));
        if (found.length) return found;
      }
    }
    return [];
  };
  return [...first(/^(?!\._)[^/]+\.e2s?allpat$/i, ["patterns/", ""]), ...first(/^e2sSample\.all$/i, ["sample/"])];
}

const two = n => String(n).padStart(2, "0");

/** The backup of `files` as one zip, `{ name, bytes }`; the files lie side by side in it, so that unpacking replaces no folder of a card. */
export function backupZip(files, when = new Date()) {
  const date = [when.getFullYear(), when.getMonth() + 1, when.getDate(), when.getHours(), when.getMinutes()].map(two).join("-");
  return { name: `GELUMPE-Backup-${date}.zip`, bytes: zipFiles(files) };
}
