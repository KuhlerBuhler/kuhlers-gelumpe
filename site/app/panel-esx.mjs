/**
 * The ESX-1's front in the emulator: every control sends what the ESX-1 service takes (POST /input: a key by its row
 * and column of the key matrix, a knob as the 10-bit value of the converter, the endless dial, the Effect switch,
 * power), and the LEDs and the display's symbols show what the OS switched on. Numbers and names come from
 * data/panel-esx.mjs. An own schematic drawing in token colours, no artwork, logo or photo of the device.
 */
import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { holdable, shiftKey, dialPointer, valuePopup, freeControl, endlessDial, labelled } from "./panel.mjs";
import { Accumulator, WheelGovernor, DRAG_PX_PER_DETENT, WHEEL_PX_PER_DETENT, FREE_CENTER, clamp, rawOf } from "./dials.mjs";
import {
  KEYS, LEDS, KNOBS, ANALOG, DIAL, SYMBOLS, PART_BARS, EFFECTS, EFFECT_SWITCH, effectStep, KNOB_MAX, KNOB_OFF_ANGLE, KNOB_RELEASED, RIBBON_TOUCHED_MAX,
} from "../../data/panel-esx.mjs";
import { t } from "./i18n.mjs";

const byId = list => Object.fromEntries(list.map(c => [c.id, c]));
const K = byId(KEYS);
const L = byId(LEDS);
const N = byId(KNOBS);
const A = byId(ANALOG);
const S = byId(SYMBOLS);

/** The part keys left to right, as on the front. */
const PARTS = ["drum1", "drum2", "drum3", "drum4", "drum5", "drum6a", "drum6b", "drum7a", "drum7b", "accent", "keyboard1", "keyboard2", "stretch1", "stretch2", "slice", "audioInPart"];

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

  // Positions in a 1280 x 740 space, the layout of the front in the owner's manual; CSS scales the space.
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
  const SYMBOL_KEYS = { rec: "rec", stop: "stop", play: "play" };
  /** A key of the matrix. Its LEDs light it; PLAY's three together are as bright as the brightest. */
  const key = (c, { name = c.label, fit = false } = {}) => {
    const symbol = SYMBOL_KEYS[c.id];
    const b = el("button", { type: "button", className: "cee-esx-btn", id: `${pre}-${c.id}` }, [
      symbol ? icon(symbol) : el("span", { className: "cee-esx-label", textContent: c.label }),
    ]);
    if (symbol) b.title = name;
    if (fit) b.classList.add("cee-esx-btn-fit");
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
  /** A key at its place, with what is printed above it for SHIFT or a second function; under the step keys it is below. */
  const keyAt = (c, x, y, w, h, { below = false, ...options } = {}) => [
    at(key(c, options), x, y, w, h),
    ...(c.alt ? [at(set(el("span", { className: "cee-esx-alt", textContent: c.alt }), { "aria-hidden": "true" }), x - 6, below ? y + h + 2 : y - 13, w + 12, 11)] : []),
  ];

  /** An LED beside a key, with its printed name; the green row lights green. `w` the width of LED and name. */
  const lamp = (c, x, y, { text = c.label, side = "right", green = false, w = 70 } = {}) => {
    const dot = el("span", { className: "cee-esx-led" });
    if (green) dot.dataset.color = "green";
    const node = set(el("span", { className: `cee-esx-lamp cee-esx-lamp-${side}`, id: `${pre}-${c.id}` }, [
      dot, ...(text ? [el("span", { className: "cee-esx-lamp-name", textContent: text })] : []),
    ]), { "aria-hidden": "true" });
    node.dataset.lit = "off";
    onLed(c.led, v => {
      dot.style.setProperty("--cee-esx-glow", String(v));
      node.dataset.lit = v > LIT ? "on" : "off";
    });
    return at(node, x, y, side === "below" ? 30 : w, side === "below" ? 26 : 14);
  };

  /** A potentiometer on the converter: 0 to 127 on the page, 0 to 1023 to the service. */
  const knob = c => freeControl(front, c, {
    center: c.center ? FREE_CENTER : null,
    emit: value => send({ kind: "knob", index: c.index, value: rawOf(value, KNOB_MAX) }, `knob-${c.index}`),
  });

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

  /** The Effect TYPE switch: 16 positions, one message `{kind: "effect", value}` per position, the FX type. */
  const effectSwitch = () => {
    let type = 0;                          // the emulator starts with no column closed: FX type 0, REVERB
    const name = el("span", { className: "cee-esx-effect-name", ariaHidden: "true" });
    const dial = set(el("div", { className: "cee-esx-dial cee-esx-switch", id: `${pre}-effect`, tabIndex: 0 }, [el("span", { className: "cee-esx-mark" })]), {
      role: "slider", "aria-label": t("panel.esx.effect"), "aria-valuemin": 0, "aria-valuemax": EFFECTS.length - 1,
    });
    const show = () => {
      dial.style.setProperty("--cee-esx-angle", String(effectStep(type) * EFFECT_DEG));
      dial.setAttribute("aria-valuenow", String(effectStep(type)));
      dial.setAttribute("aria-valuetext", EFFECTS[type]);
      name.textContent = EFFECTS[type];
    };
    // Clockwise is one position on: the next name printed around the switch.
    const turn = steps => {
      if (!steps) return;
      type = (type + steps + EFFECTS.length * 4) % EFFECTS.length;
      show();
      send({ kind: "effect", value: type }, "effect");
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
    const control = labelled(dial, EFFECT_SWITCH.label, cls);
    control.append(name);
    return control;
  };

  /** The endless dial right of the display. */
  const dial = () => endlessDial(front, DIAL, send);

  /** Master Volume, Tube Gain and Audio In Level are analog only: drawn, they send nothing. */
  const dummy = (c, x, y, w, h) => at(set(el("span", { className: "cee-esx-control" }, [
    el("span", { className: "cee-esx-label", textContent: c.label }),
    el("span", { className: "cee-esx-dial cee-esx-fixed", style: `--cee-esx-angle:${KNOB_OFF_ANGLE[c.id]}` }, [el("span", { className: "cee-esx-mark" })]),
  ]), { "aria-hidden": "true" }), x, y, w, h);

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

  // The power switch sits on the back of the device; the drawing puts it in the top left corner.
  const power = holdable(el("button", { type: "button", className: "btn icon cee-esx-power", id: `${pre}-power`, title: t("panel.esx.power.hint") }), down => send({ kind: "power", down }));
  power.setAttribute("aria-label", t("panel.power"));

  const section = (name, x, y, w, h) => at(set(el("span", { className: "cee-esx-section" }, name ? [el("span", { className: "cee-esx-section-name", textContent: name })] : []), { "aria-hidden": "true" }), x, y, w, h);

  // The part keys and the step keys share one pitch, 16 across, right of the arpeggiator.
  const PITCH = 61;
  const col = n => 280 + PITCH * n;
  const PART_NAMES = { drum: "DRUM PART", keyboard: "KEYBOARD PART", stretch: "STRETCH PART" };
  const partName = id => {
    const group = Object.keys(PART_NAMES).find(g => id.startsWith(g) && id !== "keyboard");
    return group ? `${PART_NAMES[group]} ${K[id].label}` : K[id].label;
  };

  return {
    build(lcd) {
      const root = set(el("div", { className: "cee-esx", id: pre, "data-power": "off" }), { role: "group", "aria-label": t("panel.esx.device") });
      const screen = el("div", { className: "cee-esx-screen" }, [
        el("div", { className: "cee-esx-glass" }, [
          lcd,
          // The symbols are what the glass shows; a screen reader hears the two lines of text instead.
          el("div", { className: "cee-esx-modes", ariaHidden: "true" }, [symbol(S.pattern), symbol(S.song), symbol(S.sample)]),
          el("div", { className: "cee-esx-flags", ariaHidden: "true" }, [
            symbol(S.card, icon("folder")), symbol(S.knob, icon("sliders")), symbol(S.original),
          ]),
          el("div", { className: "cee-esx-status", ariaHidden: "true" }, [
            el("div", { className: "cee-esx-status-names" }, [symbol(S.play), symbol(S.swing), symbol(S.accent), symbol(S.output)]),
            el("div", { className: "cee-esx-bars" }, PART_BARS.map(bar)),
          ]),
        ]),
      ]);
      // The left half: the analog knobs, the display with the key column, BEAT and the dial right of it, the cursor keys
      // and the mode keys under it, the transport row. The right half: EFFECT under the tubes, PART COMMON, MODULATION
      // with FILTER under it. Along the bottom: ARPEGGIATOR on the left, the part keys, the row with SHIFT and the two
      // select rows, the step keys.
      const body = el("div", { className: "cee-esx-body" }, [
        at(power, 24, 46, 40, 40),
        at(set(el("span", { className: "cee-esx-label cee-esx-power-label" }, [icon("power")]), { "aria-hidden": "true" }), 24, 30, 40, 12),
        dummy(A.masterVolume, 104, 42, 46, 46), dummy(A.tubeGain, 196, 42, 46, 46), dummy(A.audioInLevel, 324, 42, 46, 46),
        at(screen, 24, 112, 392, 150),
        ...keyAt(K.audioInThru, 430, 112, 98, 28, { fit: true }),
        ...keyAt(K.tempoLock, 430, 148, 98, 28, { fit: true }),
        ...keyAt(K.bpmScan, 430, 184, 98, 28, { fit: true }),
        ...keyAt(K.write, 430, 234, 98, 28),
        lamp(L.beat, 534, 150, { side: "below" }),
        at(dial(), 566, 126, 74, 74),
        ...keyAt(K.cursorUp, 24, 274, 56, 30, { name: t("panel.esx.up") }),
        ...keyAt(K.cursorDown, 24, 316, 56, 30, { name: t("panel.esx.down") }),
        ...keyAt(K.pattern, 90, 358, 84, 26), ...keyAt(K.partEdit, 182, 358, 84, 26), ...keyAt(K.stepEdit, 274, 358, 84, 26),
        ...keyAt(K.song, 366, 358, 84, 26), ...keyAt(K.sample, 458, 358, 84, 26), ...keyAt(K.global, 550, 358, 84, 26),
        ...keyAt(K.reset, 24, 410, 72, 50, { fit: true }), ...keyAt(K.rec, 104, 410, 72, 50, { name: t("panel.rec") }),
        ...keyAt(K.stop, 184, 410, 72, 50, { name: "STOP/CANCEL" }), ...keyAt(K.play, 264, 410, 110, 50, { name: t("panel.play") }),
        ...keyAt(K.tap, 382, 410, 70, 50), ...keyAt(K.partMute, 460, 410, 80, 50, { fit: true }), ...keyAt(K.solo, 548, 410, 80, 50),

        section("EFFECT", 652, 112, 178, 356),
        at(effectSwitch(), 706, 132, 70, 70),
        at(knob(N.fxEdit1), 672, 246, 44, 44), at(knob(N.fxEdit2), 766, 246, 44, 44),
        lamp(L.chain12, 664, 310, { w: 80 }), lamp(L.chain23, 664, 328, { w: 80 }),
        lamp(L.fx1, 756, 302), lamp(L.fx2, 756, 318), lamp(L.fx3, 756, 334),
        ...keyAt(K.editSelect, 748, 362, 76, 24, { fit: true }),
        ...keyAt(K.fxChain, 660, 428, 78, 24, { fit: true }), ...keyAt(K.fxMotionSeq, 748, 428, 76, 24, { name: "EFFECT MOTION SEQ", fit: true }),

        section("PART COMMON", 842, 24, 222, 444),
        at(knob(N.pitch), 866, 56, 48, 48), at(knob(N.pan), 990, 56, 48, 48),
        at(knob(N.egTime), 866, 134, 48, 48), at(knob(N.level), 990, 134, 48, 48),
        at(knob(N.startPoint), 866, 212, 48, 48),
        lamp(L.smooth, 956, 212), lamp(L.trigHold, 956, 228),
        ...keyAt(K.motionSeq, 952, 250, 100, 24, { name: "PART COMMON MOTION SEQ", fit: true }),
        lamp(L.ampEgDecay, 858, 294), lamp(L.ampEgGate, 858, 310),
        lamp(L.partFx1, 958, 288), lamp(L.partFx2, 958, 304), lamp(L.partFx3, 958, 320),
        ...keyAt(K.ampEg, 852, 340, 94, 24), ...keyAt(K.fxSelect, 952, 340, 100, 24, { fit: true }),
        ...keyAt(K.roll, 852, 378, 94, 24), ...keyAt(K.fxSend, 952, 378, 100, 24, { fit: true }),
        ...keyAt(K.reverse, 852, 416, 94, 24, { fit: true }),

        section("MODULATION", 1076, 24, 180, 270),
        at(knob(N.speed), 1094, 56, 48, 48), at(knob(N.depth), 1190, 56, 48, 48),
        lamp(L.modSaw, 1086, 124), lamp(L.modSquare, 1086, 140), lamp(L.modTriangle, 1086, 156), lamp(L.modSampleHold, 1086, 172), lamp(L.modEg, 1086, 188),
        lamp(L.destPitch, 1176, 140), lamp(L.destCutoff, 1176, 156), lamp(L.destAmp, 1176, 172), lamp(L.destPan, 1176, 188),
        ...keyAt(K.modType, 1086, 214, 74, 24, { name: "MODULATION TYPE" }),
        ...keyAt(K.bpmSync, 1086, 254, 74, 24, { fit: true }), ...keyAt(K.modDest, 1172, 254, 74, 24, { name: "MODULATION DEST" }),

        section("FILTER", 1076, 316, 180, 160),
        at(knob(N.cutoff), 1096, 340, 40, 40), at(knob(N.resonance), 1194, 340, 40, 40),
        at(knob(N.egInt), 1146, 398, 40, 40),
        ...keyAt(K.filterType, 1084, 446, 60, 22, { name: "FILTER TYPE" }),
        lamp(L.lpf, 1150, 442, { w: 50 }), lamp(L.hpf, 1202, 442, { w: 50 }), lamp(L.bpf, 1150, 458, { w: 50 }), lamp(L.bpfPlus, 1202, 458, { w: 50 }),

        section("ARPEGGIATOR", 24, 500, 236, 226),
        at(ribbon(N.ribbon), 52, 530, 72, 184), at(slider(N.slider), 174, 530, 40, 184),

        section("DRUM PART", col(0) - 4, 500, PITCH * 10, 76), section("KEYBOARD PART", col(10) - 4, 500, PITCH * 2, 76),
        section("STRETCH PART", col(12) - 4, 500, PITCH * 2, 76),
        ...PARTS.flatMap((id, n) => keyAt(K[id], col(n), 512, PITCH - 6, 56, { name: partName(id), fit: id === "accent" || id === "audioInPart" })),

        ...keyAt(K.shift, 280, 588, 38, 38),
        ...keyAt(K.patternSet, 326, 594, 76, 26, { fit: true }), ...keyAt(K.keyboard, 408, 594, 76, 26, { fit: true }),
        ...keyAt(K.left, 492, 594, 42, 26, { name: t("panel.esx.left") }), ...keyAt(K.right, 540, 594, 42, 26, { name: t("panel.esx.right") }),
        ...Array.from({ length: 8 }, (_, n) => lamp(L[`green${n + 1}`], 600 + n * 46, 588, { text: "", green: true })),
        ...Array.from({ length: 8 }, (_, n) => lamp(L[`red${n + 1}`], 600 + n * 46, 606, { text: String(n + 1) })),
        ...Array.from({ length: 16 }, (_, n) => keyAt(K[`step${n + 1}`], col(n), 636, PITCH - 6, 64, { name: t("panel.esx.step", { label: n + 1 }), below: true })).flat(),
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
    },
    /** The display's symbols from the 64 bytes of its own characters (the CGRAM part of the display event). */
    showSymbols(cgram) {
      for (const { row, bit, node } of dots) node.dataset.lit = cgram && (cgram[row] >> bit) & 1 ? "on" : "off";
    },
    /** The keys held for the next start, as the service's POST /start takes them: [[row, column], ...]. */
    held() {
      return [...held.values()].map(({ c }) => [c.row, c.column]);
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
      for (const show of restings) show();
      if (!on) popup.close();
    },
  };
}
