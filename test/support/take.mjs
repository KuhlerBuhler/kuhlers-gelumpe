/** A take as the native recording writes it (tools/patch/recording_format.s): 48 kHz, 16 bit, a header of 512 bytes, `seconds` of a rising ramp. */
export function takeWav(seconds, channels) {
  const audio = seconds * 48000 * 2 * channels;
  const bytes = new Uint8Array(512 + audio);
  const view = new DataView(bytes.buffer);
  const put = (at, tag, size) => { bytes.set(new TextEncoder().encode(tag), at); view.setUint32(at + 4, size, true); };
  put(0, "RIFF", bytes.length - 8);
  bytes.set(new TextEncoder().encode("WAVE"), 8);
  put(12, "JUNK", 460);
  put(480, "fmt ", 16);
  view.setUint16(488, 1, true);
  view.setUint16(490, channels, true);
  view.setUint32(492, 48000, true);
  view.setUint32(496, 96000 * channels, true);
  view.setUint16(500, 2 * channels, true);
  view.setUint16(502, 16, true);
  put(504, "data", audio);
  for (let i = 0; i < audio / 2; i++) view.setInt16(512 + i * 2, (i % 2000) - 1000, true);
  return bytes;
}
