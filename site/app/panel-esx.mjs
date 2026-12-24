/**
 * The ESX-1's front in the emulator: every control sends what the ESX-1 service takes (POST /input: a key by its row
 * and column of the key matrix, a knob as the 10-bit value of the converter, the endless dial, the Effect switch,
 * power), and the LEDs and the display's symbols show what the OS switched on. Numbers and names come from
 * data/panel-esx.mjs. An own schematic drawing in token colours, no artwork, logo or photo of the device.
 */
import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { holdable, shiftKey, dialPointer, valuePopup, freeControl, endlessDial, labelled } from "./panel.mjs";
import { Accumulator, WheelGovernor, DRAG_PX_PER_DETENT, WHEEL_PX_PER_DETENT, FREE_CENTER, FREE_MAX, clamp } from "./dials.mjs";
import {
  KEYS, LEDS, KNOBS, ANALOG, DIAL, SYMBOLS, PART_BARS, BAR_GROUPS, MODE_PAGES, STEP_GROUPS, EFFECTS, EFFECT_SWITCH, effectStep, SIGNED_MAX, knobRaw, knobShown, KNOB_OFF_ANGLE, KNOB_RELEASED, RIBBON_TOUCHED_MAX,
} from "../../data/panel-esx.mjs";
import { t } from "./i18n.mjs";
import { SPACE, PARTS, KEY_PLACES, KNOB_PLACES, POWER_PLACE, POWER_PRINT_PLACE, SCREEN_PLACE, SECTIONS, WINDOW, PLATE, DISPLAY_PLATE, TRANSPORT, pagesPlace, stepGroupPlace } from "./esx-layout.mjs";

const byId = list => Object.fromEntries(list.map(c => [c.id, c]));
const K = byId(KEYS);
const L = byId(LEDS);
const N = byId(KNOBS);
const A = byId(ANALOG);
const S = byId(SYMBOLS);

/** The parts whose names are too long for the row under the display. */
const BAR_NAMES = { slice: "SL", audioInPart: "AU" };

/** Brighter than this an LED counts as lit for the screen reader. */
const LIT = 0.1;
/** The Effect switch has 16 positions, 22.5 degrees apart, the first at 12 o'clock. */
const EFFECT_DEG = 360 / EFFECTS.length;
/**
 * Keys held while another is pressed (PART MUTE or SOLO and a part, PATTERN SET and a step): a mouse cannot hold one and
 * press another, so a short click latches them as SHIFT does (panel.mjs shiftKey).
 */
const LATCH = new Set(["partMute", "solo", "patternSet"]);

/**
 * A key held for the start shows it, and says so to a screen reader; let go, it says again what it said before (`was`, its
 * aria-pressed before the hold): SHIFT and the latching keys stay toggles, a key that is none says nothing.
 */
function showHeld(node, on, was = null) {
  node.dataset.held = String(on);
  if (on) node.setAttribute("aria-pressed", "true");
  else if (was === null) node.removeAttribute("aria-pressed");
  else node.setAttribute("aria-pressed", was);
}

/** The shapes printed beside the LEDs of MODULATION TYPE and AMP EG, at the stops of EG INT and at the power switch, in a box of 20 x 12. */
const SHAPES = {
  modSaw: "M1 11 8 1V11L15 1V11", modSquare: "M1 11V1H6V11H11V1H16V11", modTriangle: "M1 11 5 1 10 11 15 1 19 11",
  modSampleHold: "M1 8H5V3H9V11H13V5H18", modEg: "M1 11 4 1C6 8 11 11 18 11", ampEgDecay: "M1 11 4 1C6 8 11 11 18 11", ampEgGate: "M1 11V1H14V11H18",
  egInverted: "M1 1 4 11C6 4 11 1 18 1", switchOut: "M2 11H18M6 11V1H14V11", switchIn: "M2 11H18M6 11V7H14V11",
};

const NS = "http://www.w3.org/2000/svg";
function drawing(cls, width, height, inner) {
  const node = document.createElementNS(NS, "svg");
  set(node, { viewBox: `0 0 ${width} ${height}`, class: cls, "aria-hidden": "true", focusable: "false" });
  node.innerHTML = inner;
  return node;
}
const shape = id => drawing("cee-esx-shape", 20, 12, `<path d="${SHAPES[id]}"/>`);

/** One of the two tubes behind the window, a double triode with its middle at `x`: the glass with its tip, the two anodes between two plates, the wires to the socket. */
const tube = x => `<path class="cee-esx-tube" d="M${x - 27} 200V76C${x - 27} 54 ${x - 16} 47 ${x - 4} 45L${x} 38L${x + 4} 45C${x + 16} 47 ${x + 27} 54 ${x + 27} 76V200"/>`
  + `<rect class="cee-esx-anode" x="${x - 18}" y="84" width="14" height="60" rx="3"/><rect class="cee-esx-anode" x="${x + 4}" y="84" width="14" height="60" rx="3"/>`
  + `<path d="M${x - 21} 78H${x + 21}M${x - 21} 150H${x + 21}M${x - 11} 150V200M${x} 150V200M${x + 11} 150V200"/>`;

/** Everything printed on the case itself: the face plate, the tubes, the plates of the display and the transport keys, the effect chain, the fader's scale. */
const chassis = () => {
  const [tx, ty, tw, th] = TRANSPORT;
  const [sx, sy, sw, sh] = KNOB_PLACES.slider;
  const scale = Array.from({ length: 11 }, (_, n) => {
    const y = sy + 10 + n * (sh - 20) / 10;
    const long = n % 5 ? 8 : 14;
    return `M${sx - 6} ${y}h${-long}M${sx + sw + 6} ${y}h${long}`;
  }).join("");
  const box = n => `<rect x="652" y="${496 + n * 24}" width="34" height="16" rx="4"/><text x="669" y="${508 + n * 24}">FX${n + 1}</text>`;
  return drawing("cee-esx-chassis", SPACE.width, SPACE.height,
    `<path class="cee-esx-plate" d="${PLATE}"/>`
    + `<clipPath id="cee-esx-window"><ellipse cx="${WINDOW.cx}" cy="${WINDOW.cy}" rx="${WINDOW.rx}" ry="${WINDOW.ry}"/></clipPath>`
    + `<ellipse class="cee-esx-window" cx="${WINDOW.cx}" cy="${WINDOW.cy}" rx="${WINDOW.rx}" ry="${WINDOW.ry}"/>`
    + `<g clip-path="url(#cee-esx-window)">${WINDOW.tubes.map(tube).join("")}</g>`
    + `<path class="cee-esx-dark-plate" d="${DISPLAY_PLATE}"/>`
    + `<rect class="cee-esx-dark-plate" x="${tx}" y="${ty}" width="${tw}" height="${th}" rx="12"/>`
    + `<path class="cee-esx-print" d="${scale}M686 504H712V528H686M686 528H712V552H686"/>`
    + `<g class="cee-esx-print">${[0, 1, 2].map(box).join("")}</g>`);
};

function set(node, attrs) {
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
  return node;
}

/** `prefix` starts the ids of the controls, so a second drawing on the page does not repeat them. */
export function esxPanel(send, { prefix = "cee-esx" } = {}) {
  const pre = prefix;
  const cls = "cee-esx";
  let frontNode = null;
  let settled = null;
  const leds = new Map();
  const dots = [];
  const restings = [];
  let powered = false;
  /**
   * Keys held from power on, chosen while the ESX-1 is off: a click (or Enter, Space) holds a key or lets go of it, and
   * the power key starts with them held, as a hand does for a start mode of the bootloader (PATTERN and STEP EDIT: ND
   * VerUp). Gone once it runs.
   */
  const held = new Map();
  const onLed = (n, apply) => {
    if (!leds.has(n)) leds.set(n, []);
    leds.get(n).push(apply);
  };
  const popup = valuePopup(pre, cls);
  const front = { pre, cls, popup, restings, powered: () => powered, offAngle: KNOB_OFF_ANGLE };

  // Positions in the space of esx-layout.mjs; CSS scales it.
  const at = (node, x, y, w, h) => {
    node.classList.add("cee-esx-at");
    node.style.cssText += `--x:${x};--y:${y};--w:${w};--h:${h}`;
    return node;
  };

  const lightKey = (node, name) => v => {
    node.style.setProperty("--cee-esx-glow", String(v));
    node.dataset.lit = v >= 0.5 ? "on" : v > LIT ? "dim" : "off";
    node.setAttribute("aria-label", v > LIT ? t("panel.lit", { label: name }) : name);
  };

  // The transport keys carry the symbols printed on the device; the name is for the pointer and the screen reader.
  const SYMBOL_KEYS = { reset: ["skipBack"], rec: ["rec"], stop: ["stop"], play: ["play", "pause"] };
  /** A key of the matrix. Its LEDs light it; PLAY's three together are as bright as the brightest. */
  const key = (c, { name = c.label, fit = false, large = false, stacked = false } = {}) => {
    const symbols = SYMBOL_KEYS[c.id];
    const b = el("button", { type: "button", className: "cee-esx-btn", id: `${pre}-${c.id}` },
      symbols ? symbols.map(icon) : [el("span", { className: "cee-esx-label", textContent: stacked ? (c.print ?? c.label).replace(" ", "\n") : c.label })]);
    if (symbols) b.title = name;
    if (fit) b.classList.add("cee-esx-btn-fit");
    if (large) b.classList.add("cee-esx-btn-large");
    if (c.dark) b.dataset.dark = "";
    b.dataset.row = String(c.row);
    b.dataset.column = String(c.column);
    b.dataset.lit = "off";
    b.setAttribute("aria-label", name);
    const light = lightKey(b, name);
    const parts = c.leds.map(() => 0);
    c.leds.forEach((n, i) => onLed(n, v => { parts[i] = v; light(Math.max(...parts)); }));
    const press = down => send({ kind: "button", row: c.row, column: c.column, down });
    // first in line: while the ESX-1 is off a key is held for the start, the key's own handlers never hear it
    const hold = e => {
      if (powered) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      if (held.has(c.id)) {
        showHeld(b, false, held.get(c.id).was);
        held.delete(c.id);
      } else {
        held.set(c.id, { c, node: b, was: b.getAttribute("aria-pressed") });
        showHeld(b, true);
      }
    };
    b.addEventListener("pointerdown", e => { if (e.button === 0) hold(e); });
    b.addEventListener("keydown", e => { if ((e.key === "Enter" || e.key === " ") && !e.repeat) hold(e); });
    if (c.id === "shift") {
      b.classList.add("cee-esx-btn-round");
      b.title = t("panel.shift");
      return shiftKey(b, press);
    }
    if (LATCH.has(c.id)) {
      b.title = t("panel.esx.latch", { label: c.label });
      return shiftKey(b, press);
    }
    return holdable(b, press);
  };
  /** A key at its place, with what is printed above it for SHIFT or a second function; under the step keys it is below, a word a line. */
  const keyAt = (id, { below = false, ...options } = {}) => {
    const c = K[id];
    const [x, y, w, h] = KEY_PLACES[id];
    const alt = c.alt && set(el("span", { className: "cee-esx-alt", textContent: below ? c.alt.replace(" ", "\n") : c.alt }), { "aria-hidden": "true" });
    if (below) alt.classList.add("cee-esx-alt-below");
    return [
      at(key(c, options), x, y, w, h),
      ...(alt ? [below ? at(alt, x - 2, y + h + 15, w + 4, 20) : at(alt, x - 5, y - 14, w + 10, 11)] : []),
    ];
  };

  /** An LED beside a key with what is printed next to it, a name or a shape; `above` puts the name over it. */
  const lamp = (c, x, y, { print = c.label, above = false, green = false } = {}) => {
    const dot = el("span", { className: "cee-esx-led" });
    if (green) dot.dataset.color = "green";
    const node = set(el("span", { className: `cee-esx-lamp${above ? " cee-esx-lamp-above" : ""}`, id: `${pre}-${c.id}` }, [
      dot, ...(print ? [typeof print === "string" ? el("span", { className: "cee-esx-lamp-name", textContent: print }) : print] : []),
    ]), { "aria-hidden": "true" });
    node.dataset.lit = "off";
    onLed(c.led, v => {
      dot.style.setProperty("--cee-esx-glow", String(v));
      node.dataset.lit = v > LIT ? "on" : "off";
    });
    return at(node, x, y, above ? 32 : 76, above ? 22 : 14);
  };
  /** LEDs under each other, the first one's top left at `x`, `y`. */
  const lamps = (ids, x, y, step = 18) => ids.map((id, n) => lamp(L[id], x, y + n * step, id in SHAPES ? { print: shape(id) } : {}));

  /** Where the knobs and the Effect switch stand, as messages by control: they keep it while the ESX-1 is off. */
  const standing = new Map();

  /** Switches the `glide` knobs to 0 to 127 (true) or back to -63 to 63. */
  const glides = [];
  const showGlide = on => { for (const apply of glides) apply(on); };
  /** How brightly the key of each part is lit. */
  const partLight = new Map();
  for (const id of PARTS) onLed(K[id].leds[0], v => partLight.set(id, v));
  /** One part key lit is the selected part; PART MUTE and SOLO light the others too, and some modes light none. */
  const followPart = () => {
    const lit = PARTS.filter(id => partLight.get(id) > LIT);
    if (lit.length === 1) showGlide(lit[0].startsWith("keyboard"));
  };

  /** A potentiometer on the converter: on the page the number the ESX-1 shows, 0 to 1023 to the service. */
  const knob = c => {
    let shown = c;
    const range = ({ signed, center }) => (signed ? { center: 0, min: -SIGNED_MAX, max: SIGNED_MAX } : { center: center ? FREE_CENTER : null, min: 0, max: FREE_MAX });
    const message = value => ({ kind: "knob", index: c.index, value: knobRaw(shown, value) });
    standing.set(c.id, message(c.start));
    const bind = rescale => glides.push(on => {
      if (on !== shown.signed) return;
      shown = { ...c, signed: !on, center: on };
      rescale({ ...range(shown), value: knobShown(shown, standing.get(c.id).value) });
    });
    return freeControl(front, c, {
      ...range(c),
      start: c.start,
      bind: c.glide ? bind : null,
      emit: value => { standing.set(c.id, message(value)); send(message(value), `knob-${c.index}`); },
    });
  };

  /** The slider of the arpeggiator: the same control as a knob, drawn as a fader whose thumb follows the value. */
  const slider = c => {
    const control = knob(c);
    control.classList.add("cee-esx-fader");
    return control;
  };

  /** The ribbon: touched it reads where the finger is (bottom 0), let go it reads 1023 (data/panel-esx.mjs). */
  const ribbon = c => {
    const area = set(el("div", { className: "cee-esx-ribbon", id: `${pre}-${c.id}`, tabIndex: 0 }, [el("span", { className: "cee-esx-touchpoint" })]), {
      role: "application", "aria-label": t("panel.esx.ribbon"),
    });
    let touching = false;
    let y = RIBBON_TOUCHED_MAX / 2;
    const place = () => area.style.setProperty("--cee-esx-y", String(1 - y / RIBBON_TOUCHED_MAX));
    const follow = e => {
      const r = area.getBoundingClientRect();
      y = Math.round(clamp(1 - (e.clientY - r.top) / r.height, 0, 1) * RIBBON_TOUCHED_MAX);
      place();
    };
    // Moves only send their latest value; the touch and the letting go always go out, in their order.
    const touch = () => send({ kind: "knob", index: c.index, value: y }, `knob-${c.index}`);
    const start = () => { touching = true; area.dataset.down = "true"; send({ kind: "knob", index: c.index, value: y }); };
    const end = () => {
      if (!touching) return;
      touching = false;
      area.dataset.down = "false";
      send({ kind: "knob", index: c.index, value: KNOB_RELEASED });
    };
    area.addEventListener("pointerdown", e => {
      if (e.button !== 0) return;
      e.preventDefault();
      area.setPointerCapture?.(e.pointerId);
      area.focus();
      follow(e);
      start();
    });
    area.addEventListener("pointermove", e => { if (touching) { follow(e); touch(); } });
    for (const ev of ["pointerup", "pointercancel", "lostpointercapture"]) area.addEventListener(ev, end);
    const STEP = 32;
    area.addEventListener("keydown", e => {
      if (e.key === " " || e.key === "Enter") { e.preventDefault(); if (!e.repeat && !touching) start(); return; }
      const d = { ArrowUp: STEP, ArrowRight: STEP, ArrowDown: -STEP, ArrowLeft: -STEP }[e.key];
      if (!d) return;
      e.preventDefault();
      y = clamp(y + d, 0, RIBBON_TOUCHED_MAX);
      place();
      if (touching) touch();
    });
    area.addEventListener("keyup", e => { if (e.key === " " || e.key === "Enter") end(); });
    area.addEventListener("blur", end);
    place();
    return labelled(area, c.label, cls);
  };

  /** A control the front prints no name at: its name stays for the pointer and the screen reader. */
  const unnamed = control => { control.classList.add("cee-esx-unnamed"); return control; };

  /** The Effect TYPE switch: 16 positions, one message `{kind: "effect", value}` per position, the FX type. */
  const effectSwitch = () => {
    let type = EFFECT_SWITCH.start;
    const message = () => ({ kind: "effect", value: type });
    standing.set(EFFECT_SWITCH.id, message());
    const [x, y, size] = KNOB_PLACES.effect;
    const names = EFFECTS.map((text, n) => {
      const turn = effectStep(n) * EFFECT_DEG * Math.PI / 180;
      const side = Math.abs(Math.sin(turn)) < 0.1 ? "middle" : Math.sin(turn) > 0 ? "right" : "left";
      const px = x + size / 2 + Math.sin(turn) * (size / 2 + 11);
      const py = y + size / 2 - Math.cos(turn) * (size / 2 + (side === "middle" ? 19 : 12));
      const node = el("span", { className: "cee-esx-effect-name", textContent: text, ariaHidden: "true" });
      node.dataset.side = side;
      // On the left the names end at the switch and keep clear of the edge of EFFECT: a long one takes two lines.
      const width = side === "left" ? px - SECTIONS[0][1][0] - 4 : 80;
      return at(node, side === "right" ? px : side === "left" ? px - width : px - width / 2, py - 10, width, 20);
    });
    const dial = set(el("div", { className: "cee-esx-dial cee-esx-switch", id: `${pre}-effect`, tabIndex: 0 }, [el("span", { className: "cee-esx-mark" })]), {
      role: "slider", "aria-label": t("panel.esx.effect"), "aria-valuemin": 0, "aria-valuemax": EFFECTS.length - 1,
    });
    const show = () => {
      dial.style.setProperty("--cee-esx-angle", String(effectStep(type) * EFFECT_DEG));
      dial.setAttribute("aria-valuenow", String(effectStep(type)));
      dial.setAttribute("aria-valuetext", EFFECTS[type]);
      names.forEach((node, n) => { node.dataset.on = String(n === type); });
    };
    // Clockwise is one position on: the next name printed around the switch.
    const turn = steps => {
      if (!steps) return;
      type = (type + steps + EFFECTS.length * 4) % EFFECTS.length;
      show();
      standing.set(EFFECT_SWITCH.id, message());
      send(message(), "effect");
    };
    const drag = new Accumulator(DRAG_PX_PER_DETENT);
    const wheel = new WheelGovernor(WHEEL_PX_PER_DETENT);
    dialPointer(dial, {
      onDrag: dy => turn(drag.add(dy)),
      onWheel: (px, now) => turn(wheel.step(px, now)),
    });
    dial.addEventListener("pointerdown", () => drag.reset());
    dial.addEventListener("keydown", e => {
      const d = { ArrowUp: 1, ArrowRight: 1, ArrowDown: -1, ArrowLeft: -1 }[e.key];
      if (d) { e.preventDefault(); turn(d); }
    });
    show();
    return [...names, unnamed(at(labelled(dial, EFFECT_SWITCH.label, cls), ...KNOB_PLACES.effect))];
  };

  /** Master Volume, Tube Gain and Audio In Level are analog only: drawn, they send nothing. */
  const dummy = c => at(set(el("span", { className: "cee-esx-control" }, [
    el("span", { className: "cee-esx-label", textContent: c.label }),
    el("span", { className: "cee-esx-dial cee-esx-fixed", style: `--cee-esx-angle:${KNOB_OFF_ANGLE[c.id]}` }, [el("span", { className: "cee-esx-mark" })]),
  ]), { "aria-hidden": "true" }), ...KNOB_PLACES[c.id]);

  /** A symbol of the display: a dot of the two hidden character cells (data/panel-esx.mjs SYMBOLS). */
  const symbol = (c, content = c.label) => {
    const node = el("span", { className: "cee-esx-sym", id: `${pre}-sym-${c.id}` }, [content]);
    if (content !== c.label) node.title = c.label;
    node.dataset.lit = "off";
    dots.push({ row: c.row, bit: c.bit, node });
    return node;
  };
  /** One part's status bar. */
  const bar = c => {
    const node = el("span", { className: "cee-esx-bar", id: `${pre}-${c.id}` });
    node.dataset.lit = "off";
    dots.push({ row: c.row, bit: c.bit, node });
    return node;
  };

  // Pressed in the switch stays in, as a ballpoint pen does, and the ESX-1 is on.
  const power = holdable(el("button", { type: "button", className: "btn cee-esx-power", id: `${pre}-power`, title: t("panel.esx.power.hint") }, [
    el("span", { className: "cee-esx-power-well" }, [el("span", { className: "cee-esx-power-cap" })]),
  ]), down => send({ kind: "power", down }));
  power.setAttribute("aria-pressed", "false");
  power.setAttribute("aria-label", t("panel.power"));

  const section = ([name, place]) => at(set(el("span", { className: `cee-esx-section${place[3] ? "" : " cee-esx-section-line"}` }, [el("span", { className: "cee-esx-section-name", textContent: name })]), { "aria-hidden": "true" }), ...place);
  const knobAt = id => at(id === "slider" ? unnamed(slider(N[id])) : id === "ribbon" ? unnamed(ribbon(N[id])) : knob(N[id]), ...KNOB_PLACES[id]);

  /** The pages of a mode, a line each above its key. */
  const pages = id => at(set(el("span", { className: "cee-esx-pages", textContent: MODE_PAGES[id].join("\n") }), { "aria-hidden": "true" }), ...pagesPlace(id));
  const stepGroup = ([name, first, last]) => at(set(el("span", { className: "cee-esx-bracket", textContent: name }), { "aria-hidden": "true" }), ...stepGroupPlace(first, last));
  /** What is printed at the two stops of a knob, a text or a shape. */
  const ends = (id, prints = N[id].ends) => prints.map((print, n) => {
    const [x, y, size] = KNOB_PLACES[id];
    const node = set(el("span", { className: "cee-esx-end" }, [print]), { "aria-hidden": "true" });
    return at(node, x + size / 2 + (n ? 14 : -38), y + size - 4, 24, 13);
  });

  const PART_NAMES = { drum: "DRUM PART", keyboard: "KEYBOARD PART", stretch: "STRETCH PART" };
  const partName = id => {
    const group = Object.keys(PART_NAMES).find(g => id.startsWith(g) && id !== "keyboard");
    return group ? `${PART_NAMES[group]} ${K[id].print ?? K[id].label}` : K[id].label;
  };

  return {
    build(lcd) {
      const root = set(el("div", { className: "cee-esx", id: pre, "data-power": "off" }), { role: "group", "aria-label": t("panel.esx.device") });
      const screen = el("div", { className: "cee-esx-screen" }, [
        el("div", { className: "cee-esx-glass" }, [
          lcd,
          // The symbols are what the glass shows; a screen reader hears the two lines of text instead.
          el("div", { className: "cee-esx-modes", ariaHidden: "true" }, [
            symbol(S.card, icon("folder")), symbol(S.pattern), symbol(S.song), symbol(S.sample), symbol(S.knob, icon("sliders")), symbol(S.original),
          ]),
          el("div", { className: "cee-esx-status", ariaHidden: "true" }, [symbol(S.play), symbol(S.swing), symbol(S.accent), symbol(S.output)]),
          el("div", { className: "cee-esx-bars", ariaHidden: "true" }, PART_BARS.map(bar)),
        ]),
        el("div", { className: "cee-esx-bar-names", ariaHidden: "true" }, [
          ...PART_BARS.map(({ part }) => el("span", { textContent: BAR_NAMES[part] ?? K[part].label })),
          ...BAR_GROUPS.map(([name, bars]) => el("span", { className: "cee-esx-bracket", textContent: name, style: `grid-column: span ${bars}` })),
        ]),
      ]);
      const body = el("div", { className: "cee-esx-body" }, [
        chassis(),
        ...SECTIONS.map(section),
        at(power, ...POWER_PLACE),
        at(set(el("span", { className: "cee-esx-power-print" }, [shape("switchOut"), el("span", { textContent: "STANDBY" }), shape("switchIn"), el("span", { textContent: "ON" })]), { "aria-hidden": "true" }), ...POWER_PRINT_PLACE),
        dummy(A.masterVolume), dummy(A.tubeGain), dummy(A.audioInLevel),
        at(screen, ...SCREEN_PLACE),
        ...["audioInThru", "tempoLock", "bpmScan"].flatMap(id => keyAt(id, { fit: true })), ...keyAt("write"),
        lamp(L.beat, 456, 220, { above: true }),
        unnamed(at(endlessDial(front, DIAL, send), ...KNOB_PLACES.dial)),
        ...keyAt("cursorUp", { name: t("panel.esx.up") }), ...keyAt("cursorDown", { name: t("panel.esx.down") }),
        ...["pattern", "partEdit", "stepEdit", "song", "sample", "global"].flatMap(id => [pages(id), ...keyAt(id)]),
        ...keyAt("reset"), ...keyAt("rec", { name: t("panel.rec") }), ...keyAt("stop"), ...keyAt("play", { name: t("panel.play") }),
        ...keyAt("tap"), ...keyAt("partMute", { stacked: true }), ...keyAt("solo"),

        ...effectSwitch(), knobAt("fxEdit1"), knobAt("fxEdit2"),
        lamp(L.chain12, 707, 509, { print: "" }), lamp(L.chain23, 707, 533, { print: "" }),
        ...lamps(["fx1", "fx2", "fx3"], 762, 478, 14),
        ...keyAt("editSelect", { fit: true }), ...keyAt("fxChain"), ...keyAt("fxMotionSeq", { name: "EFFECT MOTION SEQ", fit: true }),

        ...["pitch", "pan", "egTime", "level", "startPoint"].map(knobAt), ...ends("pan"),
        ...lamps(["smooth", "trigHold"], 960, 254), ...keyAt("motionSeq", { name: "PART COMMON MOTION SEQ", fit: true }),
        ...lamps(["ampEgDecay", "ampEgGate"], 878, 372), ...lamps(["partFx1", "partFx2", "partFx3"], 972, 354),
        ...["ampEg", "fxSelect", "roll", "fxSend", "reverse"].flatMap(id => keyAt(id)),

        ...["speed", "depth"].map(knobAt), ...ends("depth"),
        ...lamps(["modSaw", "modSquare", "modTriangle", "modSampleHold", "modEg"], 1086, 150),
        ...lamps(["destPitch", "destCutoff", "destAmp", "destPan"], 1176, 168),
        ...keyAt("modType", { name: "MODULATION TYPE" }), ...keyAt("bpmSync"), ...keyAt("modDest", { name: "MODULATION DEST" }),

        ...["cutoff", "resonance", "egInt"].map(knobAt), ...ends("egInt", [shape("egInverted"), shape("ampEgDecay")]),
        ...keyAt("filterType", { name: "FILTER TYPE" }), ...lamps(["lpf", "bpf"], 1156, 564), ...lamps(["hpf", "bpfPlus"], 1204, 564),

        knobAt("ribbon"), knobAt("slider"),
        ...PARTS.flatMap(id => keyAt(id, { name: partName(id), large: K[id].label.length < 3, stacked: true })),

        ...keyAt("shift"), ...keyAt("patternSet"), ...keyAt("keyboard"),
        ...keyAt("left", { name: t("panel.esx.left") }), ...keyAt("right", { name: t("panel.esx.right") }),
        ...Array.from({ length: 8 }, (_, n) => lamp(L[`green${n + 1}`], 672 + n * 48, 722, { above: true, green: true })),
        ...Array.from({ length: 8 }, (_, n) => lamp(L[`red${n + 1}`], 672 + n * 48, 739, { print: "", above: true })),
        ...Array.from({ length: 16 }, (_, n) => keyAt(`step${n + 1}`, { name: t("panel.esx.step", { label: n + 1 }), below: true, large: true })).flat(),
        ...STEP_GROUPS.map(stepGroup),
        popup.node,
      ]);
      root.append(el("div", { className: "cee-esx-viewport" }, [body]));
      frontNode = root;
      return root;
    },
    /** LED brightness from the service, 0 to 255 by LED number; unlisted LEDs keep their state unless `replace`. */
    showLeds(state, replace = false) {
      if (replace) for (const applies of leds.values()) for (const apply of applies) apply(0);
      for (const [n, v] of Object.entries(state)) for (const apply of leds.get(Number(n)) || []) apply(clamp(v / 255, 0, 1));
      followPart();
    },
    /** The display's symbols from the 64 bytes of its own characters (the CGRAM part of the display event). */
    showSymbols(cgram) {
      for (const { row, bit, node } of dots) node.dataset.lit = cgram && (cgram[row] >> bit) & 1 ? "on" : "off";
    },
    /** The keys held for the next start, as the service's POST /start takes them: [[row, column], ...]. */
    held() {
      return [...held.values()].map(({ c }) => [c.row, c.column]);
    },
    /** Where the knobs and the Effect switch stand, as POST /start takes them. */
    controls() {
      return [...standing.values()];
    },
    /** The display and the controls only mean something while the firmware runs. */
    setPower(on) {
      if (on) {
        for (const { node, was } of held.values()) showHeld(node, false, was);
        held.clear();
      }
      const root = frontNode;
      if (root) {
        root.dataset.power = on ? "on" : "off";
        root.dataset.settling = "";
        clearTimeout(settled);
        settled = setTimeout(() => delete root.dataset.settling, 400);
      }
      powered = on;
      power.setAttribute("aria-pressed", String(on));
      for (const show of restings) show();
      if (!on) {
        popup.close();
        showGlide(false);
      }
    },
  };
}
