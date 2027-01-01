/** A file of an ESX-1 with made-up samples: the parts `src/esx-file.mjs` reads, everything else is zero. */
const AUDIO = 0x250000;

/** @param {{ name: string, audio: Int16Array[], start?: number, end?: number, loop?: number, rate?: number, tuning?: [number, number] }[]} samples `end` is the last frame, `tuning` semitones (bit 7: down) and cents */
export function esxFile(samples) {
  const size = samples.reduce((sum, s) => sum + s.audio.reduce((n, a) => n + 16 + a.length * 2, 0), 0);
  const bytes = new Uint8Array(AUDIO + size);
  const view = new DataView(bytes.buffer);
  const text = (at, s) => { for (let i = 0; i < s.length; i++) bytes[at + i] = s.charCodeAt(i); };
  text(0, "KORG"); text(8, "ESX\0");
  bytes.fill(255, 0x1b0100, 0x1b0100 + 256 * 40);
  bytes.fill(255, 0x1b2900, 0x1b2900 + 128 * 44);
  const next = { 1: 0x1b0100, 2: 0x1b2900 };
  let place = 0;
  for (const { name, audio, start = 0, end = audio[0].length - 1, loop = end, rate = 44100, tuning = [0, 0] } of samples) {
    let at = next[audio.length];
    next[audio.length] += audio.length === 1 ? 40 : 44;
    text(at, name.padEnd(8));
    at += 8;
    const put = n => { view.setUint32(at, n); at += 4; };
    for (const channel of audio) {
      const to = place + 16 + channel.length * 2;
      put(place); put(to);
      view.setUint32(AUDIO + place, 0x80007fff);
      channel.forEach((x, i) => view.setInt16(AUDIO + place + 16 + i * 2, x));
      place = to;
    }
    put(start); put(end);
    if (audio.length === 1) put(loop);
    put(rate);
    bytes.set([...tuning, 0, 0, 255, 0, 0, 0], at);
  }
  return bytes;
}
