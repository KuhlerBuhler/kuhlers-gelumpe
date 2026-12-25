/** Presses on a row of samples, for the Samples page and the catalog. */

/** How long a press on a row has to stay, and how far it may move meanwhile, to pick the sample. */
const HOLD_MS = 450;
const HOLD_SLOP = 10;
const CONTROL = "input, select, label, canvas, .cee-sf-grip, button:not(.cee-sf-title)";

/**
 * A press that stays on a row picks it; while samples are picked a tap picks too, else it opens the sample.
 * @param {HTMLElement} row
 * @param {{ busy?: () => boolean, picking: () => boolean, toggle: () => void, open: () => void, menu: (x: number, y: number) => void }} acts
 */
export function pressable(row, { busy = () => false, picking, toggle, open, menu }) {
  let timer = 0;
  let held = false;
  let touch = false;
  let start = null;
  const cancel = () => { clearTimeout(timer); timer = 0; };
  const hold = () => { cancel(); held = true; toggle(); navigator.vibrate?.(10); };
  row.addEventListener("pointerdown", e => {
    cancel();
    held = false;
    touch = e.pointerType !== "mouse";
    if (e.button || !e.isPrimary || e.target.closest(CONTROL)) return;
    start = e;
    timer = setTimeout(hold, HOLD_MS);
  });
  row.addEventListener("pointermove", e => { if (timer && Math.hypot(e.clientX - start.clientX, e.clientY - start.clientY) > HOLD_SLOP) cancel(); });
  for (const type of ["pointerup", "pointercancel", "pointerleave"]) row.addEventListener(type, cancel);
  row.addEventListener("click", e => {
    // The path, not the target: the play button has already swapped its icon, so the target may be out of the page.
    if (busy() || held || e.composedPath().some(n => n.matches?.(CONTROL))) return;
    if (picking()) toggle(); else open();
  });
  row.addEventListener("contextmenu", e => {
    if (busy() || e.target.closest("input, select")) return;
    e.preventDefault();
    // Android reports a long touch as a context menu, sometimes before the timer ends.
    if (touch) { if (timer) hold(); return; }
    menu(e.clientX, e.clientY);
  });
}
