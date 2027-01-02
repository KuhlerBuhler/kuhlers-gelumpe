/** The Volume knob of the drawn Electribe turns how loud the app plays her sound over USB (usb-sound.mjs); a recording keeps its level. */
import { FREE_MAX } from "./dials.mjs";
import { usbSound } from "./usb-sound.mjs";

const KEY = "cee.volume";

/** `{ value, onChange }` for devicePanel, null where the page plays no USB sound. */
export function usbVolume() {
  if (!usbSound()) return null;
  // Squared, so that the quiet half of the way is quiet.
  const play = value => void globalThis.__TAURI__.core.invoke("sound_volume", { volume: (value / FREE_MAX) ** 2 }).catch(e => console.warn("sound volume:", e));
  let value = FREE_MAX;
  try { value = Number(localStorage.getItem(KEY) ?? FREE_MAX); } catch { /* blocked storage: full */ }
  if (!(value >= 0 && value <= FREE_MAX)) value = FREE_MAX;
  if (value !== FREE_MAX) play(value);
  return {
    value,
    onChange(next) {
      play(next);
      try { localStorage.setItem(KEY, String(next)); } catch { /* blocked storage: until the page closes */ }
    },
  };
}
