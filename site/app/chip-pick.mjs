/** A row of chips to pick from, with a field for words of one's own: each becomes a chip that goes when it is clicked. */
import { el } from "./fields.mjs";
import { t } from "./i18n.mjs";
import { icon } from "./icons.mjs";

const OWN_LENGTH = 40;

/**
 * @param {string} id
 * @param {string} label
 * @param {{ options: { value: string, text: string, not?: string }[], one?: boolean, onChange?: () => void }} options one: exactly one is picked, at first the first; not: the value that goes when this one is picked
 */
export function chipPick(id, label, { options, one = false, onChange = () => {} }) {
  let offered = options;
  const title = el("span", { className: "ui-field-label", id: `${id}-label`, textContent: label });
  const own = el("input", { type: "text", className: "input cee-chip-own", id: `${id}-own`, maxLength: OWN_LENGTH, placeholder: t("soundai.own"), autocomplete: "off" });
  own.setAttribute("aria-label", t("soundai.own.label", { group: label }));
  const group = el("div", { className: "ui-chipgroup", id, role: "group" });
  group.setAttribute("aria-labelledby", title.id);

  const chips = () => [...group.querySelectorAll(".ui-chip")];
  const pressed = chip => chip.getAttribute("aria-pressed") === "true";
  const press = (chip, on) => chip.setAttribute("aria-pressed", String(on));
  const typed = () => own.value.split(",").map(word => word.trim()).filter(Boolean);

  function chip({ value, text }, mine = false) {
    const node = el("button", { type: "button", className: "ui-chip" }, mine ? [text, icon("x")] : text);
    node.dataset[mine ? "own" : "value"] = value;
    if (mine) node.title = t("soundai.own.remove", { word: text });
    press(node, mine);
    return node;
  }
  /** One that is not picked any more leaves no own chip behind, and the first one stands in where one has to be picked. */
  function settle(latest = null) {
    for (const c of chips()) {
      const not = latest && offered.find(o => o.value === latest.dataset.value)?.not;
      if (latest && c !== latest && (one || (not && c.dataset.value === not))) press(c, false);
      if ("own" in c.dataset && !pressed(c)) {
        if (c === document.activeElement) own.focus({ preventScroll: true });
        c.remove();
      }
    }
    if (one && !chips().some(pressed)) press(chips()[0], true);
  }
  function add(words) {
    for (const word of one ? words.slice(-1) : words) {
      const there = chips().find(c => (c.dataset.own ?? c.textContent).toLowerCase() === word.toLowerCase());
      const node = there ?? chip({ value: word, text: word }, true);
      if (!there) own.before(node);
      press(node, true);
      settle(node);
    }
  }
  function take() {
    const words = typed();
    own.value = "";
    add(words);
    onChange();
  }

  group.addEventListener("ui:toggle", event => {
    settle(pressed(event.target) ? event.target : null);
    onChange();
  });
  own.addEventListener("keydown", event => {
    if (event.key !== "Enter" || event.isComposing || !typed().length) return;
    event.preventDefault();
    take();
  });
  own.addEventListener("input", () => { if (own.value.includes(",") && typed().length) take(); });

  function draw(values = []) {
    const mine = chips().filter(c => "own" in c.dataset);
    group.replaceChildren(...offered.map(option => chip(option)), ...mine, own);
    for (const c of chips()) if (values.includes(c.dataset.value)) press(c, true);
    settle();
  }
  draw();

  const value = () => ({ ids: chips().filter(c => pressed(c) && c.dataset.value).map(c => c.dataset.value), own: chips().filter(c => "own" in c.dataset).map(c => c.dataset.own) });
  return {
    node: el("div", { className: "ui-field" }, [title, group]),
    value,
    /** Takes over what still stands in the field. */
    finish() { if (typed().length) take(); },
    set({ ids, own: words }) {
      for (const c of chips()) if ("own" in c.dataset) c.remove();
      own.value = "";
      draw(ids);
      add(words);
    },
    /** Offers other chips; what is picked and still offered stays picked. */
    offer(options) { const { ids } = value(); offered = options; draw(ids); },
  };
}
