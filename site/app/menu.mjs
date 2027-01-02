/** The small menu that opens at a button or a row. */
import { el } from "./fields.mjs";

/** A menu at a button or the pointer, `entries` as [text, act, props]; it closes on a choice, a press elsewhere, Escape and scrolling. */
export function openMenu(x, y, entries, opener) {
  document.querySelector(".cee-sf-menu")?.dispatchEvent(new Event("close"));
  const own = new AbortController();
  const menu = el("div", { className: "cee-sf-menu", role: "menu", popover: "manual" }, entries.map(([label, act, props]) => el("button", { type: "button", role: "menuitem", textContent: label, onclick: () => { close(true); act(); }, ...props })));
  const close = refocus => { own.abort(); menu.remove(); if (refocus) opener.focus({ preventScroll: true }); };
  const buttons = [...menu.children];
  menu.addEventListener("close", () => close(false));
  menu.addEventListener("keydown", e => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (step) {
      e.preventDefault();
      const active = buttons.filter(b => !b.disabled);
      active[(active.indexOf(document.activeElement) + step + active.length) % active.length].focus();
    } else if (e.key === "Escape" || e.key === "Tab") { e.preventDefault(); close(true); }
  });
  document.addEventListener("pointerdown", e => { if (!menu.contains(e.target)) close(false); }, { capture: true, signal: own.signal });
  // The event of a scroll that was over before the menu opened can come after it.
  const top = opener.getBoundingClientRect().top;
  window.addEventListener("scroll", () => { if (opener.getBoundingClientRect().top !== top) close(false); }, { capture: true, signal: own.signal });
  // While a window is open, only what is in it can be used.
  (opener.closest("dialog") ?? document.body).append(menu);
  // In the top layer, above the toasts.
  menu.showPopover();
  menu.style.left = `${Math.max(0, Math.min(x, innerWidth - menu.offsetWidth))}px`;
  menu.style.top = `${y + menu.offsetHeight > innerHeight ? Math.max(0, y - menu.offsetHeight) : y}px`;
  buttons.find(b => !b.disabled)?.focus({ preventScroll: true });
}
