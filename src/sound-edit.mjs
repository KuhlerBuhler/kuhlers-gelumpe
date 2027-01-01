/**
 * Editing a sound of one or two channels: cut a stretch out, keep one, copy and paste, silence, level, fades, reverse, with
 * undo and redo. The sound is a list of pieces that point into arrays nobody changes, so a step keeps the list and the few
 * samples it computed, and undo gives back the same bits. All positions are samples, `to` is the first one after the stretch.
 * No DOM.
 */
import { loopCandidates } from "./loop-cut.mjs";
import { loudness } from "./sound-eq.mjs";

const PEAK = 10 ** (-1 / 20);
const SEAM_MS = 5;
const START_MS = 1;
const LOOP_MS = 10;
/** Quieter than this below the loudest sample counts as silence at the ends of a sound. */
const SILENCE = 10 ** (-45 / 20);
const SILENCE_ROOM_MS = 5;
/** What sounds are brought to when they are to be equally loud, in LUFS. */
const EVEN_LUFS = -14;

/** @typedef {{ src: Float32Array[], from: number, to: number, gain: number, back: boolean }} Piece */
/** @typedef {{ at: number, bar: boolean }} Beat a beat of the grid; `bar` marks the first one of a bar */

const whole = src => ({ src, from: 0, to: src[0].length, gain: 1, back: false });
const lengthOf = pieces => pieces.reduce((sum, p) => sum + p.to - p.from, 0);

/** @param {Piece[]} pieces @returns {Piece[]} */
function slice(pieces, from, to) {
  const out = [];
  let at = 0;
  for (const p of pieces) {
    const length = p.to - p.from;
    const a = Math.max(0, from - at);
    const b = Math.min(length, to - at);
    if (a < b) out.push(p.back ? { ...p, from: p.to - b, to: p.to - a } : { ...p, from: p.from + a, to: p.from + b });
    at += length;
  }
  return out;
}

function render(pieces, channels) {
  const [only] = pieces;
  if (pieces.length === 1 && only.src.length === channels && only.gain === 1 && !only.back && only.from === 0 && only.to === only.src[0].length) return only.src;
  const out = Array.from({ length: channels }, () => new Float32Array(lengthOf(pieces)));
  let at = 0;
  for (const { src, from, to, gain, back } of pieces) {
    src.forEach((data, c) => {
      const target = out[c].subarray(at, at + to - from);
      target.set(data.subarray(from, to));
      if (back) target.reverse();
      if (gain !== 1) for (let i = 0; i < target.length; i++) target[i] *= gain;
    });
    at += to - from;
  }
  return out;
}

const range = (sound, from, to) => sound.map(data => data.subarray(Math.max(0, from), Math.max(0, to)));
const reversed = sound => sound.map(data => Float32Array.from(data).reverse());

export function peakOf(sound, from = 0, to = sound[0].length) {
  let peak = 0;
  for (const data of sound) for (let i = from; i < to; i++) peak = Math.max(peak, Math.abs(data[i]));
  return peak;
}

/**
 * `tail`, the end of what plays first, faded into `lead`, what stood before the next sound: the last sample then runs on into
 * that sound without a step. Both are as long as each other. The level stays even, whether the two are alike or not.
 */
function seam(tail, lead) {
  const n = tail[0].length;
  let ab = 0;
  let aa = 0;
  let bb = 0;
  tail.forEach((data, c) => { for (let i = 0; i < n; i++) { ab += data[i] * lead[c][i]; aa += data[i] ** 2; bb += lead[c][i] ** 2; } });
  const alike = aa > 0 && bb > 0 ? Math.max(0, ab / Math.sqrt(aa * bb)) : 0;
  return whole(tail.map((data, c) => Float32Array.from(data, (x, i) => {
    const b = (i + 0.5) / n;
    const a = 1 - b;
    return (a * x + b * lead[c][i]) / Math.sqrt(a * a + b * b + 2 * a * b * alike);
  })));
}

/** `sound` with as many channels as asked for. */
const withChannels = (sound, channels) => {
  if (sound.length === channels) return sound;
  return channels === 1 ? [sound[0].map((x, i) => (x + sound[1][i]) / 2)] : [sound[0], sound[0]];
};

/**
 * @param {Float32Array[]} source one or two channels of equal length; they are kept, not copied, and must not change
 * @param {number} rate
 */
export function soundEdit(source, rate) {
  const channels = source.length;
  const samples = ms => Math.round((ms * rate) / 1000);
  /** @type {{ pieces: Piece[], beats: Beat[] }[]} */
  let steps = [{ pieces: [whole(source)], beats: [] }];
  let now = 0;
  let sound = source;
  let mono = null;

  const show = () => { sound = render(steps[now].pieces, channels); mono = null; };
  function push(pieces, beats = steps[now].beats) {
    steps = [...steps.slice(0, now + 1), { pieces, beats }];
    now++;
    show();
  }
  const part = (from, to) => slice(steps[now].pieces, from, to);
  const end = () => sound[0].length;
  const before = (from, n) => range(sound, from - n, from);

  /** `left` followed by `right`, with the last samples of `left` faded into `lead`, the sound that stood before `right`. */
  function join(left, right, lead) {
    const n = Math.min(lead[0].length, lengthOf(left));
    if (!n || !right.length) return [...left, ...right];
    const at = lengthOf(left) - n;
    const last = slice(left, at, at + n);
    return [...slice(left, 0, at), seam(render(last, channels), lead.map(data => data.subarray(data.length - n))), ...right];
  }

  /** The stretch with each sample times `level(i)`, computed at once. */
  const shaped = (from, to, level) => (to > from ? [whole(range(sound, from, to).map(data => Float32Array.from(data, (x, i) => x * level(i, to - from))))] : []);

  /** The stretch at another level; inside the sound the level moves there and back within a few milliseconds. */
  function level(from, to, gain) {
    const ramp = Math.min(samples(SEAM_MS), (to - from) >> 1);
    const a = from > 0 ? from + ramp : from;
    const b = to < end() ? to - ramp : to;
    push([
      ...part(0, from),
      ...shaped(from, a, (i, n) => 1 + (gain - 1) * ((i + 1) / n)),
      ...part(a, b).map(p => ({ ...p, gain: p.gain * gain })),
      ...shaped(b, to, (i, n) => gain + (1 - gain) * ((i + 1) / n)),
      ...part(to, end()),
    ]);
  }

  /** The beats of a stretch, counted from its start. */
  const beatsIn = (from, to) => steps[now].beats.filter(b => b.at >= from && b.at < to).map(b => ({ ...b, at: b.at - from }));

  const closed = (from, to) => join(part(0, from), part(to, end()), before(to, samples(SEAM_MS)));
  /** A stretch on its own. As a loop, its end runs on into its start; else a new edge gets a very short fade. */
  function alone(from, to, loop) {
    const half = (to - from) >> 1;
    if (loop) {
      const n = Math.min(samples(LOOP_MS), from, half);
      return [...part(from, to - n), ...(n ? [seam(range(sound, to - n, to), before(from, n))] : [])];
    }
    const a = from > 0 ? from + Math.min(samples(START_MS), half) : from;
    const b = to < end() ? to - Math.min(samples(SEAM_MS), half) : to;
    return [...shaped(from, a, (i, n) => (i + 1) / n), ...part(a, b), ...shaped(b, to, (i, n) => 1 - (i + 1) / n)];
  }

  const edit = {
    rate,
    get channels() { return sound; },
    get length() { return end(); },
    /** Both channels as one, for looking at the sound. */
    get mono() { return (mono ??= withChannels(sound, 1)[0]); },
    get canUndo() { return now > 0; },
    get canRedo() { return now < steps.length - 1; },
    undo() { if (now > 0) { now--; show(); } },
    redo() { if (now < steps.length - 1) { now++; show(); } },

    /** @type {Beat[]} The beats move with the sound they belong to. */
    get beats() { return steps[now].beats; },
    set beats(beats) { steps[now].beats = beats; },

    /** Takes the stretch out and closes the gap: what is left is shorter by exactly the stretch. The whole sound cannot go. */
    cutOut(from, to) {
      if (to <= from || to - from >= end()) return;
      if (from === 0 || to === end()) { edit.keep(from === 0 ? to : 0, from === 0 ? end() : from); return; }
      const beats = steps[now].beats.flatMap(b => (b.at < from ? [b] : b.at < to ? [] : [{ ...b, at: b.at - (to - from) }]));
      push(closed(from, to), beats);
    },
    /** How cutOut() would sound around the seam: the last `around` samples before the stretch and the first behind it. */
    gap(from, to, around) { return render(slice(closed(from, to), from - around, from + around), channels); },

    /** Only the stretch stays. */
    keep(from, to, { loop = false } = {}) { if (to > from) push(alone(from, to, loop), beatsIn(from, to)); },
    /** What keep() would leave, without doing it. */
    stretch(from, to, { loop = false } = {}) { return render(alone(from, to, loop), channels); },

    /** The stretch for paste(), of this sound or of another one at the same rate. */
    copy(from, to) {
      return {
        length: to - from,
        sound: range(sound, from, to).map(data => data.slice()),
        lead: before(from, samples(SEAM_MS)).map(data => data.slice()),
        beats: beatsIn(from, to),
      };
    },

    /** Puts a copy in at `at`; what stood there moves behind it. */
    paste(clip, at) {
      const fit = data => withChannels(data, channels);
      const n = Math.min(samples(SEAM_MS), at);
      // A copy from the very start of a sound has nothing before it: what plays first then fades out.
      const lead = fit(clip.lead).map(data => { const out = new Float32Array(n); const last = data.subarray(Math.max(0, data.length - n)); out.set(last, n - last.length); return out; });
      const head = join(part(0, at), [whole(fit(clip.sound))], lead);
      const { beats } = steps[now];
      push(join(head, part(at, end()), before(at, samples(SEAM_MS))), [
        ...beats.filter(b => b.at < at),
        ...clip.beats.map(b => ({ ...b, at: b.at + at })),
        ...beats.filter(b => b.at >= at).map(b => ({ ...b, at: b.at + clip.length })),
      ]);
    },

    /** Another version of the whole sound, `ratio` times as long, with the beats at their new places. */
    retime(channels, ratio) { push([whole(channels)], steps[now].beats.map(b => ({ ...b, at: Math.round(b.at * ratio) }))); },

    silence(from, to) { if (to > from) level(from, to, 0); },

    /** Changes the level by `gain`, at most up to full scale. Returns the factor used. */
    amplify(from, to, gain) {
      const peak = peakOf(sound, from, to);
      if (!peak) return 1;
      const used = Math.min(gain, Math.max(1, 1 / peak));
      if (used !== 1) level(from, to, used);
      return used;
    },

    /** Brings the loudest sample of the stretch to -1 dBFS. */
    normalize(from, to) {
      const peak = peakOf(sound, from, to);
      if (peak && Math.abs(PEAK / peak - 1) > 1e-4) level(from, to, PEAK / peak);
    },

    /** Brings the stretch to the loudness every sound gets this way, as far as its peaks leave room. */
    even(from, to) {
      const peak = peakOf(sound, from, to);
      const loud = loudness(range(sound, from, to), rate);
      if (!peak || loud === null) return;
      const gain = Math.min(10 ** ((EVEN_LUFS - loud) / 20), PEAK / peak);
      if (Math.abs(gain - 1) > 1e-3) level(from, to, gain);
    },

    /** Where the sound begins and ends, without the silence before and behind it. */
    heard() {
      const least = peakOf(sound) * SILENCE;
      const loud = i => sound.some(data => Math.abs(data[i]) > least);
      let from = 0;
      let to = end();
      while (from < to && !loud(from)) from++;
      while (to > from && !loud(to - 1)) to--;
      const room = samples(SILENCE_ROOM_MS);
      return from === to ? { from: 0, to: end() } : { from: Math.max(0, from - room), to: Math.min(end(), to + room) };
    },

    /** Puts `other`, as long as the stretch, in its place; inside the sound the two run into each other within a few milliseconds. */
    replace(from, to, other) {
      const ramp = Math.min(samples(SEAM_MS), (to - from) >> 1);
      const mixed = other.map((data, c) => Float32Array.from(data, (x, i) => {
        const near = Math.min(from > 0 ? (i + 1) / ramp : 1, to < end() ? (to - from - i) / ramp : 1, 1);
        return near === 1 ? x : sound[c][from + i] * (1 - near) + x * near;
      }));
      push([...part(0, from), whole(mixed), ...part(to, end())]);
    },

    fadeIn(from, to) { if (to > from) push([...part(0, from), ...shaped(from, to, (i, n) => i / n), ...part(to, end())]); },
    fadeOut(from, to) { if (to > from) push([...part(0, from), ...shaped(from, to, (i, n) => 1 - (i + 1) / n), ...part(to, end())]); },

    reverse(from, to) {
      if (to <= from) return;
      const n = Math.min(samples(SEAM_MS), to - from);
      const turned = part(from, to).reverse().map(p => ({ ...p, back: !p.back }));
      const beats = steps[now].beats.map(b => (b.at > from && b.at < to ? { ...b, at: from + to - b.at } : b)).sort((p, q) => p.at - q.at);
      const head = join(part(0, from), turned, reversed(range(sound, to, to + n)));
      push(join(head, part(to, end()), before(to, n)), beats);
    },
  };
  return edit;
}

/** The beat nearest to `pos`, or of `bars` the nearest first beat of a bar; `pos` itself when there is none within `reach`. */
export function snapBeat(beats, pos, reach, { bars = false } = {}) {
  let best = pos;
  let near = reach;
  for (const { at, bar } of beats) {
    if (bars && !bar) continue;
    if (Math.abs(at - pos) <= near) { near = Math.abs(at - pos); best = at; }
  }
  return best;
}

/** loopCandidates() for beats that no longer stand in one even row, since something was cut out or put in. */
export function beatCandidates(mono, rate, beats, period, bars) {
  const even = (a, b) => Math.abs(b.at - a.at - period) < rate / 500;
  const rows = [];
  for (const [i, beat] of beats.entries()) {
    const row = rows.at(-1);
    const first = row?.findIndex(b => b.bar) ?? -1;
    if (row && even(beats[i - 1], beat) && (first < 0 || beat.bar === ((row.length - first) % 4 === 0))) row.push(beat);
    else rows.push([beat]);
  }
  return rows.flatMap(row => {
    const down = row.findIndex(b => b.bar);
    return down < 0 ? [] : loopCandidates(mono, rate, row.map(b => b.at / rate), down, bars);
  }).sort((p, q) => q.score - p.score).slice(0, 5);
}
