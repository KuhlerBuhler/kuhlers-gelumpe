/**
 * The takes of the native recording, SD:Recordings/REC0001.WAV to REC9999.WAV at the root of the card: their names, what a WAV
 * header says about one, and the list and the bytes from the connected Electribe over USB (FILE READ with BLECH.FILE_REC, read
 * only, docs/hintergrund/aufnahmen-lesen.md). The same files straight from a card: site/app/recordings-source.mjs.
 */
import { BLECH } from "./protocol.mjs";
import { prepare } from "./usb-update.mjs";
import { wavChunks } from "./sample-file.mjs";
import { TextError } from "./text.mjs";

/** The folder at the root of the card (tools/patch/recording_writer.s rec_directory). */
export const TAKE_FOLDER = "Recordings";
/** The bytes at the start of a take that hold its whole WAV header: the audio starts at 512. */
export const TAKE_HEAD = 512;
/** How much is read between two looks at the abort signal. */
const PIECE = 0x40000;

export const takeName = number => `REC${String(number).padStart(4, "0")}.WAV`;

/** The number in a take's file name, null for any other file. */
export function takeNumber(name) {
  const number = Number(/^REC(\d{4})\.WAV$/i.exec(name)?.[1] ?? 0);
  return number || null;
}

/** `{ seconds, channels }` of a take of `size` bytes from its first TAKE_HEAD bytes; null when they are no finished WAV header. */
export function takeInfo(head, size) {
  let chunks;
  try { chunks = wavChunks(head); } catch { return null; }
  if (!chunks.fmt || chunks.fmt.size < 16 || !chunks.data) return null;
  const view = new DataView(head.buffer, head.byteOffset, head.byteLength);
  const channels = view.getUint16(chunks.fmt.at + 2, true);
  const perSecond = view.getUint32(chunks.fmt.at + 4, true) * channels * (view.getUint16(chunks.fmt.at + 14, true) >> 3);
  return perSecond ? { seconds: Math.max(0, size - chunks.data.at) / perSecond, channels } : null;
}

async function prepareTakes(session) {
  const model = await prepare(session);
  const info = await session.sender.blechInfo(model);
  if (!(info.flags & BLECH.FLAG_REC)) throw new TextError("recordings.tooOld");
  return { model, sender: session.sender };
}

/** The takes on the card of the connected Electribe, newest number first: `{ number, name, size, busy, head }`, `busy` while it is being recorded. */
export function listDeviceTakes(session) {
  return session.exclusive(async () => {
    const { model, sender } = await prepareTakes(session);
    const takes = [];
    for (const take of await sender.takeList(model)) {
      const head = take.busy ? null : await sender.takeRead(take.number, 0, Math.min(TAKE_HEAD, take.size), model);
      takes.push({ ...take, name: takeName(take.number), head });
    }
    return takes.sort((a, b) => b.number - a.number);
  });
}

/**
 * A take from the card of the connected Electribe as a WAV Blob, every block checked against its CRC-32. `onProgress(done, total)` in
 * bytes; `signal` (an AbortSignal) stops it between two pieces with its reason.
 */
export function readDeviceTake(session, { number, size }, onProgress = () => {}, signal) {
  return session.exclusive(async () => {
    const { model, sender } = await prepareTakes(session);
    const parts = [];
    onProgress(0, size);
    for (let at = 0; at < size; at += PIECE) {
      signal?.throwIfAborted();
      const length = Math.min(PIECE, size - at);
      parts.push(await sender.takeRead(number, at, length, model, done => onProgress(at + done, size)));
    }
    return new Blob(parts, { type: "audio/wav" });
  });
}
