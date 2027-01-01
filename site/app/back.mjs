/**
 * Going back on a phone. Android's back gesture and button ask the page (MainActivity.kt) through window.__GELUMPE_BACK,
 * and only when nothing is left to go back to does the app leave the screen.
 */
const KEPT = 30;
/** The Zurück of the pages that ask or show one thing after the other. */
const STEPS = ".cee-detail-back, #cee-patch-back, #cee-patch-esx-back, #cee-sample-ai-back, #cee-rescue-back, #cee-card-back";
const shows = node => !!node && node.getClientRects().length > 0 && !node.disabled;
/** The emulator and the real device are two modes of one entry, and its mode decides which of them opens. */
const entry = id => (id === "device" ? "emu" : id);

/** `areas()` are the pages (ui.tabs), `close` functions that each close something open and say whether they did. */
export function backWay({ areas, close, home = "start" }) {
  const before = [];
  let last = null;
  let going = false;

  function go(act) {
    going = true;
    try { act(); } finally { going = false; }
    return true;
  }
  function closeDialog() {
    const open = [...document.querySelectorAll("dialog[open]")];
    const dialog = open.find(d => d.contains(document.activeElement)) ?? open.at(-1);
    if (!dialog) return false;
    if (dialog.dispatchEvent(new Event("cancel", { cancelable: true }))) dialog.close("cancel");
    return true;
  }
  function stepBack() {
    const button = [...document.querySelectorAll(STEPS)].find(shows);
    button?.click();
    return !!button;
  }
  /** One crumb up in the title. A crumb that leads to where one already is does not count. */
  function crumbUp() {
    const title = document.querySelector("#cee-nav-title");
    const crumb = [...title.querySelectorAll(".cee-crumb-link")].filter(shows).at(-1);
    if (!crumb) return false;
    const was = title.textContent;
    go(() => crumb.click());
    if (entry(areas().current) === before.at(-1)) before.pop();
    return title.textContent !== was || !!document.querySelector("dialog[open]");
  }
  function pageBefore() {
    const { current, select } = areas();
    while (before.length) {
      const id = before.pop();
      const shut = document.getElementById(`cee-tab-${id}`)?.getAttribute("aria-disabled") === "true";
      if (id !== entry(current) && !shut) return go(() => select(id));
    }
    return current !== home && go(() => select(home));
  }

  return {
    /** To call with every page that opens. */
    opened(id) {
      if (last && !going && entry(last) !== entry(id)) { before.push(entry(last)); if (before.length > KEPT) before.shift(); }
      last = id;
    },
    /** One step back; false when the start page is open and nothing else. */
    back: () => closeDialog() || close.some(act => act()) || stepBack() || crumbUp() || pageBefore(),
  };
}
