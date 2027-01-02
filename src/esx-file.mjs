/**
 * The samples of an ESX-1 or EMX-1 file (`.esx`), big-endian throughout. Their patterns and slices stay out: an Electribe 2 has no
 * place for them. Layout in `docs/hintergrund/esx-datei.md`. No DOM.
 */
import { toWav16 } from "./loop-cut.mjs";
import { FIRST_USER, SampleFileError, editEntry, entryFromWav, wavChunks } from "./sample-file.mjs";

const HEADS = [{ at: 0x1b0100, size: 40, count: 256, channels: 1 }, { at: 0x1b2900, size: 44, count: 128, channels: 2 }];
const AUDIO = 0x250000;
/** Before the audio of every channel: a mark, its place and its number. */
const AUDIO_HEAD = 16;
const NONE = 0xffffffff;
/** Where the record of a sample file has the loop start, in bytes of audio. */
const LOOP_START = 44;
/** The device plays every sample at this rate, moved by its tuning. */
const PLAY_RATE = 44100;
/** What plays faster keeps a rate up to this and gets the rest as TUNE, in semitones. */
const RATE_MAX = 48000;

const magic = (b, at, text) => [...text].every((ch, i) => b[at + i] === ch.charCodeAt(0));

/** @returns {{ name: string, channels: number, rate: number, tune: number, problem: string|null, entry: () => Uint8Array }[]} `entry` gives the WAV */
export function parseEsxFile(bytes) {
  if (bytes.length < AUDIO || !magic(bytes, 0, "KORG") || !magic(bytes, 8, "ESX\0")) throw new SampleFileError("samplefile.notEsx");
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
  const samples = [];
  for (const { at, size, count, channels } of HEADS) {
    for (let i = 0; i < count; i++) {
      const head = at + i * size;
      const places = Array.from({ length: channels }, (_, c) => ({ from: view.getUint32(head + 8 + c * 8), to: view.getUint32(head + 12 + c * 8) }));
      if (places[0].from === NONE) continue;
      const values = head + 8 + channels * 8;
      const start = view.getUint32(values);
      const end = view.getUint32(values + 4);
      // A stereo sample has no loop start.
      const loop = channels === 1 ? view.getUint32(values + 8) : end;
      const rateAt = values + (channels === 1 ? 12 : 8);
      const recorded = view.getUint32(rateAt);
      const tuning = view.getUint8(rateAt + 4);
      const semitones = (tuning & 0x80 ? -1 : 1) * ((tuning & 0x7f) + view.getUint8(rateAt + 5) / 100);
      const played = PLAY_RATE * 2 ** (semitones / 12);
      // The tuning counts whole cents; as long as nobody tuned the sample, its own rate is the exact one.
      const exact = Math.abs(12 * Math.log2(recorded / played)) < 0.02 ? recorded : played;
      const tune = Math.max(0, Math.ceil(12 * Math.log2(exact / RATE_MAX)));
      const rate = Math.round(exact / 2 ** (tune / 12));
      const frames = Math.min(end + 1, ...places.map(({ from, to }) => Math.floor((Math.min(to, bytes.length - AUDIO) - from - AUDIO_HEAD) / 2))) - start;
      samples.push({
        name: String.fromCharCode(...bytes.subarray(head, head + 8)).replace(/\0.*$/s, "").trim(), channels, rate, tune,
        problem: frames > 0 ? null : new SampleFileError("samplefile.cut").message,
        entry() {
          const wav = toWav16(places.map(() => new Float32Array(frames)), rate);
          const out = new DataView(wav.buffer);
          places.forEach(({ from }, c) => { for (let n = 0; n < frames; n++) out.setInt16(44 + (n * channels + c) * 2, view.getInt16(AUDIO + from + AUDIO_HEAD + (start + n) * 2), true); });
          if (loop >= end) return wav;
          const entry = editEntry(entryFromWav(wav, FIRST_USER, ""), { oneShot: false });
          new DataView(entry.buffer).setUint32(wavChunks(entry).korg.at + 8 + LOOP_START, Math.max(loop - start, 0) * 2, true);
          return entry;
        },
      });
    }
  }
  return samples;
}
