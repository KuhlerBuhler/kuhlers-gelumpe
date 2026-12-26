// Spettro, an app under TOOLS: the spectrum of the selected part or, after MENU, of everything together (ALL), 64 bars from
// 20 Hz to 20 kHz (EDIT>: 20 Hz to 2 kHz), 0 to 96 dB, with the frequency in Hz at the loudest peaks. The dots mark what each
// bar reached and fall slowly, the numbers belong to them. EDIT< holds the picture. Pads, knobs and all other keys go on
// working. The firmware's capture service computes it (korg.audio, API 42); capture, FFT and the first Spettro are by Luigi
// (GitHub reflectiveboi, PR #429). Sampler only: on the blue Electribe the app says so.
korg.app("Spettro", "TOOLS");
const MIX = 25;
const bins = new Array(64);
const hz = new Array(64);
const top = new Array(64); // the dots
const topHz = new Array(64);
const peaks = new Array(32);
const left = new Array(4);
const right = new Array(4);
const text = new Array(4);
let mix = korg.store.get(0, 0);
let opened = 0;
let hold = 0;
let bass = 0;
let shown = -1;
let found = 0;
let draws = 0;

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

// Lets the dots fall and lists the peaks among them: 5 dB or more above the valley on either side.
function measure() {
  korg.audio.spectrum(bins, 64, bass);
  korg.audio.frequency(hz, 64, bass);
  let rising = 0;
  let edge = 96;
  let at = 0;
  found = 0;
  for (let i = 0; i < 64; i++) {
    let level = top[i] - 2;
    if (bins[i] >= level) { level = bins[i]; topHz[i] = hz[i]; }
    top[i] = level;
    if (rising) {
      if (level > edge) { edge = level; at = i; }
      else if (edge - level > 4) { peaks[found] = at; found++; rising = 0; edge = level; }
    } else if (level < edge) edge = level;
    else if (level - edge > 4) { rising = 1; edge = level; at = i; }
  }
}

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
  let x = at * 2 + 1 - (width >> 1);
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
  if (source != shown) { shown = source; for (let i = 0; i < 64; i++) top[i] = 0; draws = 0; }
  if (status == 0) {
    draws = 1 - draws;
    if (draws) { measure(); return; } // the next frame draws it: both in one take too long
  }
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
  for (let i = 0; i < 64; i++) {
    const h = bins[i] >> 1;
    if (h > 0) korg.display.rect(i * 2, 56 - h, 1, h);
    if (top[i] > 1) korg.display.pixel(i * 2, 55 - (top[i] >> 1), 1);
  }
  // the loudest peaks down to 48 dB below the top one
  let n = 0;
  let least = 23;
  for (let tries = 0; tries < 6 && n < 4; tries++) {
    let best = -1;
    let level = least;
    for (let i = 0; i < found; i++) if (peaks[i] >= 0 && top[peaks[i]] > level) { best = i; level = top[peaks[i]]; }
    if (best < 0) return;
    if (tries == 0 && level > 71) least = level - 48;
    n = n + label(peaks[best], n);
    peaks[best] = -1;
  }
});
