/** Reading what a person picks for a catalog: sample files of an Electribe 2, an ESX-1 or EMX-1, WAVs, folders and pattern files. */
import { parseEsxFile } from "../../src/esx-file.mjs";
import { toWav16 } from "../../src/loop-cut.mjs";
import { PatternFile } from "../../src/pattern.mjs";
import { giveSlots, movePlayedSlots, soundFacts, usedSlots } from "../../src/sample-catalog.mjs";
import { applyPlan, emptySampleFile, parseSampleFile, planChange } from "../../src/sample-file.mjs";
import { entryOn } from "./catalogs.mjs";
import { decodeFile, RATE } from "./sample-editor-page.mjs";

/** What a file dialog offers. */
export const ACCEPT = ".all,.ALL,.esx,.ESX";
export const ACCEPT_WAV = ".wav,.WAV";
export const ACCEPT_PATTERNS = ".e2sallpat,.e2allpat";
const bytesOf = async file => new Uint8Array(await file.arrayBuffer());
const isPatterns = name => /\.e2s?allpat$/i.test(name);
const baseName = name => name.replace(/\.[^.]*$/, "");

/**
 * A sound that came in: a WAV, with the slot it had in its file. `values` go over those in the WAV.
 * @typedef {{ name: string, wav: Uint8Array, slot?: number, values?: { category?: number, tune?: number, level?: boolean, oneShot?: boolean }, bpm?: number }} Sound
 * What belongs together: a sample file as it is in `bytes`, or sounds. A WAV that lay in no folder has no name.
 * @typedef {{ name: string|null, bytes?: Uint8Array, sounds: Sound[], unread: Broken[] }} SoundGroup unread: the samples of `bytes` that cannot be read
 * @typedef {{ name: string, problem: string }} Broken
 */

function groupOf(name, bytes) {
  const { samples } = parseSampleFile(bytes);
  return {
    name, bytes,
    sounds: samples.filter(s => !s.problem).map(({ slot, name: called, offset, length }) => ({ slot, name: called, wav: bytes.subarray(offset, offset + length) })),
    unread: samples.filter(s => s.problem).map(s => ({ name: `${s.slot + 1} ${s.name}`.trim(), problem: s.problem })),
  };
}

/** A WAV of another kind than an Electribe plays goes through the browser's own reader. */
async function loadWav(file) {
  const wav = await bytesOf(file);
  try { soundFacts(wav); } catch (problem) {
    const channels = await decodeFile(file).catch(() => { throw problem; });
    return toWav16(channels, RATE);
  }
  return wav;
}

const patternsFrom = (name, parsed, bytes) => ({ name, blue: parsed.blue, used: usedSlots(Array.from({ length: parsed.count }, (_, i) => parsed.pattern(i + 1)), { blue: parsed.blue }), bytes });

export async function readPatterns(file) {
  const bytes = await bytesOf(file);
  return patternsFrom(file.name, PatternFile.parse(bytes, { blue: true }), bytes);
}

/** A pattern file whose patterns play their samples on the slots of `moves` (movePlayedSlots). */
export function movedPatterns(name, bytes, moves) {
  const file = PatternFile.parse(bytes, { blue: true });
  movePlayedSlots(file, moves);
  return patternsFrom(name, file, file.toBytes());
}

/**
 * @param {File[]} files
 * @param {{ step?: (name: string, done: number, total: number) => void, signal?: AbortSignal }} [options]
 * @returns {Promise<{ groups: SoundGroup[], patterns: Awaited<ReturnType<typeof readPatterns>>|null, broken: Broken[] }>}
 */
export async function readFiles(files, { step = () => {}, signal } = {}) {
  const groups = [];
  const folders = new Map();
  const broken = [];
  let patterns = null;
  const attempt = async (name, work) => { try { await work(); } catch (e) { broken.push({ name, problem: e?.message ?? String(e) }); } };
  for (const [i, file] of files.entries()) {
    signal?.throwIfAborted();
    step(file.name, i, files.length);
    const name = baseName(file.name);
    if (isPatterns(file.name)) await attempt(file.name, async () => { patterns = await readPatterns(file); });
    else if (/\.all$/i.test(file.name)) await attempt(file.name, async () => { groups.push(groupOf(name, await bytesOf(file))); });
    else if (/\.esx$/i.test(file.name)) {
      await attempt(file.name, async () => {
        const sounds = [];
        for (const { name: called, tune, problem, entry } of parseEsxFile(await bytesOf(file))) {
          if (problem) broken.push({ name: called, problem });
          else sounds.push({ name: called, wav: entry(), ...(tune ? { values: { tune } } : {}) });
        }
        groups.push({ name, sounds, unread: [] });
      });
    } else if (/\.wav$/i.test(file.name)) {
      await attempt(file.name, async () => {
        const wav = await loadWav(file);
        const folder = file.webkitRelativePath.split("/").at(-2) || null;
        if (!folders.has(folder)) { folders.set(folder, { name: folder, sounds: [], unread: [] }); groups.push(folders.get(folder)); }
        folders.get(folder).sounds.push({ name, wav });
      });
    }
  }
  return { groups, patterns, broken };
}

/** A sample file with these sounds; `left` found no slot. */
export function buildFile(sounds) {
  const empty = emptySampleFile();
  const { placed, left } = giveSlots(sounds, new Set());
  const broken = [];
  const add = placed.flatMap(({ sound, slot }) => { try { return [{ slot, bytes: entryOn(sound, slot) }]; } catch (e) { broken.push({ name: sound.name, problem: e.message }); return []; } });
  return { bytes: applyPlan(empty, planChange(empty, parseSampleFile(empty), { add })), left, broken };
}
