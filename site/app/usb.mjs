import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { t } from "./i18n.mjs";
import { e2Icon } from "./e2-art.mjs";

const WORDS = {
  present: ["ok", "usb.present", "usb.short.present"],
  connected: ["ok", "usb.connected", "usb.short.connected"],
  absent: ["off", "usb.absent", "usb.short.absent"],
  unknown: ["off", "usb.unknown", "usb.short.unknown"],
};

/**
 * The USB state of the navbar: the plug icon and a short word, lit while an Electribe is plugged in, with a small
 * Electribe next to the plug then. A click leads to the device page. Screen readers hear the change.
 */
export function usbIndicator(root, watch, open) {
  const note = el("span", { className: "ui-sr-only", role: "status" });
  const word = el("span", { className: "cee-usb-word" });
  const e2 = e2Icon("");
  e2.setAttribute("aria-hidden", "true");
  const button = el("button", { type: "button", className: "cee-usb-button", id: "cee-usb-button", onclick: open }, [icon("usb"), e2, word]);
  const badge = el("span", { className: "cee-usb", id: "cee-usb" }, [button, note]);
  root.append(badge);
  watch.subscribe(state => {
    const [tone, key, short] = WORDS[state];
    const text = t(key);
    badge.dataset.tone = tone;
    badge.dataset.state = state;
    badge.title = text;
    word.textContent = t(short);
    // The name starts with the visible word (WCAG 2.5.3, label in name); on a phone the word is hidden and the plug alone has no name.
    button.setAttribute("aria-label", `${word.textContent}, ${text}`);
    e2.toggleAttribute("hidden", tone !== "ok");
    note.textContent = text;
  });
  return badge;
}
