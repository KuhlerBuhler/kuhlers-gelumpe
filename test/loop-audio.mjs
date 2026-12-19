/** Synthetic signals for the loop and key tests, made in the test: no audio file goes into the repository. */
export const RATE = 48000;

export function rng(seed = 1) {
  let s = seed >>> 0;
  return () => { s = (Math.imul(s, 1664525) + 1013904223) >>> 0; return s / 4294967296 * 2 - 1; };
}

/** Adds `shape(i)` for i in 0..length at `at` seconds. */
const burst = (x, at, length, amp, shape) => {
  const from = Math.round(at * RATE);
  for (let i = 0; i < length && from + i < x.length; i++) x[from + i] += amp * shape(i);
};

export const clickAt = (x, at, amp = 0.8) => burst(x, at, 240, amp, i => Math.sin((2 * Math.PI * 1000 * i) / RATE) * Math.exp(-i / 50));
export const kickAt = (x, at, amp = 0.9) => burst(x, at, 9600, amp, i => Math.sin((2 * Math.PI * 55 * i) / RATE) * Math.exp(-i / 2400));
export function hatAt(x, at, rand, amp = 0.2) {
  let prev = 0;
  burst(x, at, 1200, amp, i => { const n = rand(); const d = n - prev; prev = n; return d * Math.exp(-i / 250); });
}

/** One click on every beat. */
export function clickTrack(bpm, seconds, offset = 0) {
  const x = new Float32Array(Math.round(seconds * RATE));
  for (let t = offset; t < seconds - 0.1; t += 60 / bpm) clickAt(x, t);
  return x;
}

/** A kick that is loud on the first beat of a bar and soft elsewhere, hats on every beat; `lead` beats of hats only before the first bar. */
export function drumTrack(bpm, seconds, lead = 0) {
  const x = new Float32Array(Math.round(seconds * RATE));
  const rand = rng(7);
  const beat = 60 / bpm;
  for (let i = 0; i * beat < seconds - 0.4; i++) {
    const t = 0.1 + i * beat;
    hatAt(x, t, rand);
    if (i >= lead && (i - lead) % 4 === 0) kickAt(x, t, 0.9);
    else if (i >= lead) kickAt(x, t, 0.12);
  }
  return x;
}
