/**
 * An Electribe steered from a phone (src-tauri/src/nearby/steer.rs carries the texts). The computer follows its own drawing, whether that shows
 * the emulator or the device on the cable, and plays the phone's inputs into it; the phone shows the picture on its drawing.
 */
const STALE_MS = 5000;
const RETRY_MS = 100;
/** The largest text the line takes (FRAME in secure.rs). */
export const LONGEST = 8 * 1024 - 1;

const INPUTS = { button: { index: "number", down: "boolean" }, encoder: { index: "number", delta: "number" }, knob: { index: "number", value: "number" },
  pad: { index: "number", down: "boolean", velocity: "number" }, touch: { x: "number", y: "number", down: "boolean" } };

/** An input of the drawing as the other side sent it; null for anything else. */
export function inputOf(raw) {
  const fields = raw && Object.hasOwn(INPUTS, raw.kind) ? INPUTS[raw.kind] : null;
  if (!fields) return null;
  const cmd = { kind: raw.kind };
  for (const [name, type] of Object.entries(fields)) {
    if (raw[name] === undefined) continue;
    if (typeof raw[name] !== type || (type === "number" && !Number.isFinite(raw[name]))) return null;
    cmd[name] = raw[name];
  }
  return cmd;
}

const toText = bytes => btoa(String.fromCharCode(...bytes));
const toBytes = text => Uint8Array.from(atob(text), c => c.charCodeAt(0));
/** Two pixels of the emulator's display levels (0 to 15) per byte. */
export const packShade = levels => Uint8Array.from({ length: levels.length / 2 }, (_, i) => Math.min(levels[i * 2], 15) << 4 | Math.min(levels[i * 2 + 1], 15));
export const unpackShade = packed => Uint8Array.from({ length: packed.length * 2 }, (_, i) => (i & 1 ? packed[i >> 1] & 15 : packed[i >> 1] >> 4));

const through = async (bytes, stream) => new Uint8Array(await new Response(new Blob([bytes]).stream().pipeThrough(stream)).arrayBuffer());
/** Most of a display is empty: packed, it takes a fraction of the time over Bluetooth. */
export const pack = async bytes => toText(await through(bytes, new CompressionStream("deflate-raw")));
export const unpack = text => through(toBytes(text), new DecompressionStream("deflate-raw"));

/** The computer's side. `pass(text)` gives whether the line took it. */
export function steerHost(pass, emulator) {
  let changed = {};
  let waiting = false;               // the phone has not drawn the last picture yet
  let timer = null;
  let over = false;
  const held = new Map();            // what the phone holds down: its key to the input that lets it go

  const later = ms => { clearTimeout(timer); timer = setTimeout(() => { waiting = false; void flush(); }, ms); };
  async function flush() {
    if (over || waiting || !Object.keys(changed).length) return;
    const { picture, ...rest } = changed;
    changed = {};
    waiting = true;
    const texts = [];
    if (Object.keys(rest).length) texts.push(rest);
    if (picture) texts.push({ [picture.shade ? "shade" : "bytes"]: await pack(picture.shade ? packShade(picture.shade) : picture.bytes), light: picture.light });
    texts.at(-1).ask = 1;
    for (const text of texts) {
      if (await pass(JSON.stringify(text)).catch(() => false)) continue;
      changed = { ...rest, ...(picture && { picture }), ...changed };
      return later(RETRY_MS);
    }
    // A phone whose page sleeps answers nothing; it gets the newest picture now and then until it is back.
    if (waiting) later(STALE_MS);
  }

  const unfollow = emulator.follow(change => { Object.assign(changed, change); void flush(); });
  return {
    hear({ drawn, input }) {
      if (drawn) { waiting = false; clearTimeout(timer); void flush(); }
      const cmd = inputOf(input);
      if (!cmd) return;
      const key = `${cmd.kind}-${cmd.index ?? ""}`;
      if (cmd.down) held.set(key, { kind: cmd.kind, ...(cmd.index !== undefined && { index: cmd.index }), down: false });
      else if (cmd.down === false) held.delete(key);
      emulator.input(cmd);
    },
    stop() {
      over = true;
      clearTimeout(timer);
      unfollow();
      for (const cmd of held.values()) emulator.input(cmd);
    },
  };
}

/** The phone's side. `onPower(on)`: whether anything runs on the computer; `onWhy(text)`: why it does not take an input. */
export function steerGuest(pass, emulator, { onPower, onWhy }) {
  emulator.external(true, true, { steer: input => pass(JSON.stringify({ input })) });
  return {
    async hear({ power, leds, knobs, why, bytes, shade, light, ask }) {
      if (power !== undefined) { emulator.setPower(power); onPower(power); }
      if (leds) emulator.drawLeds(leds);
      if (knobs) emulator.turnKnobs(knobs);
      if (why) onWhy(why);
      if (bytes) emulator.drawBytes(await unpack(bytes), light);
      if (shade) emulator.drawShade(unpackShade(await unpack(shade)), light);
      if (ask) void pass(JSON.stringify({ drawn: 1 }));
    },
    stop() { emulator.external(false); },
  };
}
