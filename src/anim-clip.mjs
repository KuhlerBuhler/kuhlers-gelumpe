/**
 * An animation as the app edits it, a clip: its pictures in order and how they run. The file the firmware reads (BLLA) is made
 * from it and read back into it; the format is in src/loading-anim.mjs.
 *
 *   when      "load" while the samples load (loading.blla), "off" when the Electribe is switched off (poweroff.blla)
 *   run       "once" the pictures share the time evenly, "circle" they repeat
 *   from      with "circle": this many pictures run once before the circle of the others begins
 *   seconds   with "off": how long it plays, 1 to 3
 *   pictures  128 x 64 pixels each, 1 drawn (dark), as the start image has them
 *   flags     byte 14 of the file: the firmware's own Blechy, or no animation, instead of the pictures
 */
import { animationTenths, costPerFrame, decodeAnimation, encodeAnimation, frameToPixels, HEADER_BYTES, MAX_BYTES, pixelsToFrame, SPLASH_H, SPLASH_W } from "./loading-anim.mjs";

export const MAX_PICTURES = 128;
export const SECONDS = [1, 2, 3];   // tools/patch/power_off.py PLAY_MAX_MS
const CIRCLE_MS = 96;               // the firmware's time per loop picture (tools/patch/load_bar.py)
const LOAD_MS = 5000;               // the preview takes a start as 5 seconds long, on the device it is as long as its samples take
const REST_MS = 1000;               // the last picture, or the dark display, before the preview begins again

/** What the display shows once the Electribe is off (pictureAt). */
export const DARK = -1;

const introOf = clip => (clip.run === "circle" ? Math.max(0, Math.min(clip.from ?? 0, clip.pictures.length - 1)) : 0);
/** The percent of the loading from which the circle runs; byte 5 of the file takes 1 to 99. */
const circlePercent = clip => Math.max(1, Math.min(99, Math.round(100 * introOf(clip) / clip.pictures.length)));

/** The pictures in the order they appear at power-off: that file has no loop, so a circle is written out. */
function offOrder(clip) {
  const k = clip.pictures.length;
  if (clip.run !== "circle") return clip.pictures.map((_, i) => i);
  const intro = introOf(clip);
  const steps = Math.max(k, Math.round(1000 * clip.seconds / CIRCLE_MS));
  return Array.from({ length: steps }, (_, i) => (i < intro ? i : intro + (i - intro) % (k - intro)));
}

function framesOf(clip) {
  const frames = clip.pictures.map(pixelsToFrame);
  if (clip.when === "off") return { progress: offOrder(clip).map(i => frames[i]), tenths: 10 * clip.seconds };
  // The firmware shows the last progress picture only when the loading is done: a second copy gives the last one its share.
  if (clip.run !== "circle") return { progress: [...frames, frames.at(-1)] };
  const intro = introOf(clip);
  if (!intro) return { progress: [frames[0]], loop: frames, loopFrom: 1 };
  const loopFrom = circlePercent(clip);
  // One progress picture per percent, 0 to 100.
  const progress = Array.from({ length: 101 }, (_, p) => frames[Math.min(intro - 1, Math.floor(p * intro / loopFrom))]);
  return { progress, loop: frames.slice(intro), loopFrom };
}

/** The file of a clip: { bytes, size }; `bytes` is null when it is larger than the firmware reads. */
export function clipToFile(clip) {
  const frames = { ...framesOf(clip), flags: clip.flags ?? 0 };
  const size = HEADER_BYTES + costPerFrame(frames).reduce((sum, f) => sum + f.bytes, 0);
  return { size, bytes: size > MAX_BYTES ? null : encodeAnimation(frames).bytes };
}

const same = (a, b) => a.every((x, i) => x === b[i]);

/** One picture per step instead of the copies that only stretch the time; pictures that stand unevenly long keep theirs. */
function withoutCopies(frames) {
  const runs = [];
  for (const f of frames) if (runs.length && same(runs.at(-1).frame, f)) runs.at(-1).length++; else runs.push({ frame: f, length: 1 });
  const lengths = runs.slice(0, -1).map(r => r.length);
  return !lengths.length || Math.max(...lengths) - Math.min(...lengths) <= 1 ? runs.map(r => r.frame) : frames;
}

/** A clip from a file. `when` is told by the file's time (byte 15) unless it is given. Throws on a file the firmware refuses. */
export function fileToClip(bytes, when = animationTenths(bytes) ? "off" : "load") {
  const { progress, loop, loopFrom } = decodeAnimation(bytes);
  const seconds = Math.max(1, Math.min(3, Math.round(animationTenths(bytes) / 10) || 3));
  const clip = { when, run: "once", from: 0, seconds };
  let frames;
  if (when === "load" && loop.length) {
    const before = progress.slice(0, Math.floor(loopFrom * (progress.length - 1) / 100) + 1);
    const intro = progress.length === 1 && same(progress[0], loop[0]) ? [] : withoutCopies(before);
    frames = [...intro, ...loop];
    clip.run = "circle";
    clip.from = intro.length;
  } else frames = withoutCopies(progress);
  return { ...clip, pictures: frames.map(frameToPixels) };
}

/** Which of `count` pictures stay when a clip takes at most `max`: spread evenly. */
export const evenly = (count, max = MAX_PICTURES) => (count <= max ? Array.from({ length: count }, (_, i) => i) : Array.from({ length: max }, (_, i) => Math.floor(i * count / max)));

/** Every second picture left out, the circle still beginning at the same place. */
export function thinned(clip) {
  const kept = clip.pictures.flatMap((_, i) => (i % 2 ? [] : [i]));
  return { ...clip, from: kept.filter(i => i < introOf(clip)).length, pictures: kept.map(i => clip.pictures[i]) };
}

/** How long the preview runs before it begins again. */
export function clipMs(clip) {
  if (clip.when === "off") return 1000 * clip.seconds + REST_MS;
  if (clip.run !== "circle") return LOAD_MS + REST_MS;
  const start = introOf(clip) ? LOAD_MS * circlePercent(clip) / 100 : 0;
  const round = CIRCLE_MS * (clip.pictures.length - introOf(clip));
  return start + round * Math.max(1, Math.ceil((LOAD_MS + REST_MS - start) / round));
}

/** The picture on the display `ms` after the start, as an index into the pictures, or DARK. */
export function pictureAt(clip, ms) {
  const k = clip.pictures.length;
  if (clip.when === "off") {
    if (ms >= 1000 * clip.seconds) return DARK;
    const order = offOrder(clip);
    return order[Math.floor(ms * order.length / (1000 * clip.seconds))];
  }
  if (clip.run !== "circle") return Math.min(k - 1, Math.floor(ms * k / LOAD_MS));
  const intro = introOf(clip);
  const start = intro ? LOAD_MS * circlePercent(clip) / 100 : 0;
  if (ms < start) return Math.min(intro - 1, Math.floor(ms * intro / start));
  return intro + Math.floor((ms - start) / CIRCLE_MS) % (k - intro);
}

export const blankPicture = () => new Uint8Array(SPLASH_W * SPLASH_H);
