// Spettro, an app under TOOLS: the spectrum of the selected part or, after MENU, of everything together (ALL), 64 bars from
// 20 Hz to 20 kHz (EDIT>: 20 Hz to 2 kHz), 0 to 96 dB, with the frequency in Hz at the loudest peaks. The dots mark what each
// bar reached and fall slowly, the numbers belong to them. EDIT< holds the picture. Pads, knobs and all other keys go on
// working. The firmware's capture service computes it (korg.audio, API 42); capture, FFT and the first Spettro are by Luigi
// (GitHub reflectiveboi, PR #429). Sampler only: on the blue Electribe the app says so.
korg.app("Spettro", "TOOLS");
const MIX = 25;
const bins = new Array(64);
const hz = new Array(64);
const top = new Array(66); // the dots, with an empty place on either side
const topHz = new Array(66);
const peaks = new Array(33);
const left = new Array(4);
const right = new Array(4);
const text = new Array(4);
let mix = korg.store.get(0, 0);
let opened = 0;
let hold = 0;
let bass = 0;
let shown = -1;

korg.onEvent("open", () => {
  opened = 1;
  hold = 0;
  shown = -1;
  for (let key = 0; key < 34; key++) {
    if (key != 9 && key != 8 && key != 12 && key != 10
      && key != 14 && key != 13) korg.passKeys(key, 1);
  }
});
korg.onEvent("close", () => { opened = 0; korg.audio.capture(0); });

korg.onEvent("buttonPress", (key) => {
  if (!opened) return;
  if (key == 8) hold = 1 - hold;
  if (key == 12) { bass = 1 - bass; shown = -1; }
  if (key == 9) { mix = 1 - mix; hold = 0; korg.store.set(0, mix); }
});

// Writes 52, 440, 3.2k or 12k at the dot, unless it would touch one of the n numbers there are. Returns 1 when written.
function label(at, n) {
  let f = topHz[at];
  let count = 0;
  let k = 0;
  if (f >= 9950) { f = (f + 500) / 1000; k = 1; }
  else if (f >= 1000) {
    f = (f + 50) / 100;
    text[0] = 48 + f / 10;
    text[1] = 46;
    f = f % 10;
    count = 2;
    k = 1;
  }
  if (f >= 100) { text[count] = 48 + f / 100; count++; f = f % 100; text[count] = 48 + f / 10; count++; }
  else if (f >= 10) { text[count] = 48 + f / 10; count++; }
  text[count] = 48 + f % 10;
  count++;
  if (k) { text[count] = 107; count++; }
  const width = count * 6;
  let x = at * 2 - 1 - (width >> 1);
  if (x < 1) x = 1;
  if (x + width > 127) x = 127 - width;
  for (let i = 0; i < n; i++) if (x < right[i] + 3 && x + width + 3 > left[i]) return 0;
  left[n] = x;
  right[n] = x + width;
  let y = 46 - (top[at] >> 1);
  if (y < 9) y = 9;
  korg.display.clearRect(x - 1, y - 1, width + 1, 9);
  korg.display.chars(text, x, y, count);
  return 1;
}

korg.onEvent("frame", () => {
  if (!opened) return;
  let source = korg.read.part() + 1;
  if (mix) source = MIX;
  const status = korg.audio.capture(source);
  if (hold && status == 0) return;
  if (source != shown) { shown = source; for (let i = 0; i < 66; i++) top[i] = 0; }
  korg.display.clear();
  if (mix) korg.display.text("ALL", 0, 0);
  else korg.display.textNumber("PART ", source, 0, 0);
  if (hold) korg.display.text("HOLD", 100, 0);
  korg.display.text("20", 0, 57);
  if (bass) korg.display.text("2k", 116, 57);
  else korg.display.text("20k", 110, 57);
  if (status == 2) korg.display.text("CAPTURE BUSY", 16, 27);
  if (status == 3) korg.display.text("WAIT", 16, 27);
  if (status == 4) korg.display.text("GAP", 16, 27);
  if (status == 5) korg.display.text("NO MEMORY", 16, 27);
  if (status == 6) korg.display.text("NOT ON THIS UNIT", 16, 27);
  if (status != 0) return;
  korg.audio.spectrum(bins, 64, bass);
  korg.audio.frequency(hz, 64, bass);
  let found = 0;
  let loudest = 0;
  let before = 0;
  for (let i = 0; i < 64; i++) {
    const level = bins[i];
    const h = level >> 1;
    if (h > 0) korg.display.rect(i * 2, 56 - h, 1, h);
    let peak = top[i + 1] - 1;
    if (level >= peak) { peak = level; topHz[i + 1] = hz[i]; }
    top[i + 1] = peak;
    if (peak > 1) korg.display.pixel(i * 2, 55 - (peak >> 1), 1);
    if (peak > loudest) loudest = peak;
    if (i > 0 && found < 33 && top[i] > before && top[i] >= peak) { peaks[found] = i; found++; }
    if (i > 0) before = top[i];
  }
  // the loudest peaks down to 48 dB below the top one
  let n = 0;
  for (let tries = 0; tries < 8 && n < 4; tries++) {
    let best = 0;
    let level = loudest - 48;
    if (level < 24) level = 24;
    for (let i = 0; i < found; i++) if (top[peaks[i]] > level) { best = i + 1; level = top[peaks[i]]; }
    if (!best) return;
    const at = peaks[best - 1];
    peaks[best - 1] = 0;
    n = n + label(at, n);
  }
});
