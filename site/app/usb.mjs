import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { t } from "./i18n.mjs";

const WORDS = {
  present: ["ok", "usb.present"],
  connected: ["ok", "usb.connected"],
  absent: ["off", "usb.absent"],
  silent: ["off", "usb.silent"],
  unknown: ["off", "usb.unknown"],
};

/**
 * The USB state of the navbar: the plug icon, lit while an Electribe is plugged in, its words in the tooltip. A click turns
 * the switch "Echtes Gerät" on, which connects it. Screen readers hear the change.
 */
export function usbIndicator(root, watch, open) {
  const note = el("span", { className: "ui-sr-only", role: "status" });
  const button = el("button", { type: "button", className: "cee-usb-button", id: "cee-usb-button", onclick: open }, [icon("usb")]);
  const badge = el("span", { className: "cee-usb", id: "cee-usb" }, [button, note]);
  root.append(badge);
  watch.subscribe(state => {
    const [tone, key] = WORDS[state];
    const text = t(key);
    badge.dataset.tone = tone;
    badge.dataset.state = state;
    badge.title = text;
    button.setAttribute("aria-label", text);
    note.textContent = text;
  });
  return badge;
}
