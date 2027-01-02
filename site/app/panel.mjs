/**
 * The emulated device front: every control sends the panel message the
 * firmware expects (numbers in data/panel.mjs), and the LEDs show what the
 * firmware switched on. An own drawing in token colours, no logo or brand.
 */
import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { BUTTONS, ENCODERS, KNOBS, KNOB_OFF_ANGLE, LED_ON_OFF, PADS, TOUCHPAD_MAX } from "../../data/panel.mjs";
import {
  Accumulator, WheelGovernor, DETENT_DEG, DRAG_PX_PER_DETENT, DRAG_PX_FULL_RANGE, WHEEL_PX_PER_DETENT, WHEEL_PX_FULL_RANGE,
  FREE_MAX, FREE_CENTER, CATCH_UNITS, CLICK_MAX_MS, CLICK_MAX_PX, clamp, wheelPixels, rawOf, rawOfSigned, signedOf, SIGNED_MAX, withCatch, angleOfValue,
} from "./dials.mjs";
import { t } from "./i18n.mjs";

const byId = list => Object.fromEntries(list.map(c => [c.id, c]));
const B = byId(BUTTONS);
const E = byId(ENCODERS);
const K = byId(KNOBS);

/** SHIFT clicked shorter than this stays down until the next click; held longer it is released on letting go. */
const LATCH_MAX_MS = 350;
const LIT = 0.1;
/** Keys under the display whose names are long for their width: one line, smaller type. */
const FIT = new Set(["gateArp", "touchScale", "masterFx", "mfxHold"]);

function set(node, attrs) {
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
  return node;
}

/** A second finger moves the focus to its own key: that alone lets go of nothing, leaving the window does. */
const focusLeftWindow = () => !document.hasFocus();

/** Holding a control down: pointer or Enter/Space, released on every way out. Each finger holds its own key. */
export function holdable(node, onChange) {
  let down = false;
  let pointer = null;
  const go = state => {
    if (state === down) return;
    down = state;
    node.dataset.down = String(state);
    onChange(state);
  };
  node.addEventListener("pointerdown", e => {
    if (e.button !== 0) return;
    e.preventDefault();
    if (pointer !== null) return;
    pointer = e.pointerId;
    node.setPointerCapture?.(e.pointerId);
    node.focus();
    go(true);
  });
  const release = () => { pointer = null; go(false); };
  for (const ev of ["pointerup", "pointercancel", "lostpointercapture"]) node.addEventListener(ev, e => { if (e.pointerId === pointer) release(); });
  node.addEventListener("keydown", e => {
    if ((e.key === "Enter" || e.key === " ") && !e.repeat) { e.preventDefault(); go(true); }
  });
  node.addEventListener("keyup", e => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(false); }
  });
  node.addEventListener("blur", () => { if (pointer === null || focusLeftWindow()) release(); });
  return node;
}

/**
 * SHIFT for a mouse or a finger, which cannot hold it and turn a knob at once:
 * a short click latches it down, the next click lets go. Held longer than a
 * click it behaves like the real key.
 */
export function shiftKey(node, onChange) {
  let down = false;
  let latched = false;
  let since = null;
  const show = () => {
    node.dataset.down = String(down);
    node.dataset.latched = String(latched);
    node.setAttribute("aria-pressed", String(down));
  };
  const go = state => {
    if (state === down) return;
    down = state;
    show();
    onChange(state);
  };
  let pointer = null;
  let releasing = false;
  const begin = () => {
    if (since !== null) return;
    since = performance.now();
    if (latched) { latched = false; releasing = true; go(false); return; }
    go(true);
  };
  const end = () => {
    if (since === null) return;
    const held = performance.now() - since;
    since = null;
    if (releasing) { releasing = false; return; }
    if (held < LATCH_MAX_MS) { latched = true; show(); return; }
    go(false);
  };
  node.addEventListener("pointerdown", e => {
    if (e.button !== 0) return;
    e.preventDefault();
    if (pointer !== null) return;
    pointer = e.pointerId;
    node.setPointerCapture?.(e.pointerId);
    node.focus();
    begin();
  });
  for (const ev of ["pointerup", "pointercancel", "lostpointercapture"]) node.addEventListener(ev, e => {
    if (e.pointerId !== pointer) return;
    pointer = null;
    end();
  });
  node.addEventListener("keydown", e => {
    if ((e.key === "Enter" || e.key === " ") && !e.repeat) { e.preventDefault(); begin(); }
  });
  node.addEventListener("keyup", e => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); end(); }
  });
  node.addEventListener("blur", () => {
    if (latched || since === null || (pointer !== null && !focusLeftWindow())) return;
    pointer = null;
    since = null;
    go(false);
  });
  node.setAttribute("aria-pressed", "false");
  return node;
}

/**
 * Pointer handling shared by every dial: a drag reports vertical pixels, a
 * press that hardly moved reports a click, the wheel reports its pixels.
 */
export function dialPointer(dial, { onDrag, onClick, onWheel }) {
  let last = null;
  let moved = 0;
  let at = 0;
  dial.addEventListener("pointerdown", e => {
    if (e.button !== 0) return;
    e.preventDefault();
    dial.setPointerCapture?.(e.pointerId);
    dial.focus();
    last = e.clientY;
    moved = 0;
    at = performance.now();
  });
  dial.addEventListener("pointermove", e => {
    if (last === null) return;
    const dy = last - e.clientY;
    moved += Math.abs(dy);
    last = e.clientY;
    if (dy) onDrag(dy);
  });
  const release = e => {
    if (last === null) return;
    last = null;
    if (e.type === "pointerup" && onClick && moved < CLICK_MAX_PX && performance.now() - at < CLICK_MAX_MS) onClick();
  };
  for (const ev of ["pointerup", "pointercancel", "lostpointercapture"]) dial.addEventListener(ev, release);
  dial.addEventListener("wheel", e => {
    e.preventDefault();
    onWheel(wheelPixels(e), e.timeStamp);
  }, { passive: false });
}

/** A control with its printed name above it; `cls` starts the classes of the drawing it belongs to. */
export function labelled(dial, text, cls = "cee-e2") {
  return el("div", { className: `${cls}-control` }, [el("span", { className: `${cls}-label`, textContent: text, ariaHidden: "true" }), dial]);
}

/** A small panel next to a knob to type or drag its value, in the numbers the device shows. */
export function valuePopup(pre, cls = "cee-e2") {
  const number = el("input", { type: "number", className: `input ${cls}-pop-number`, id: `${pre}-pop-number`, min: 0, max: FREE_MAX, step: 1, inputMode: "numeric" });
  const range = el("input", { type: "range", className: "ui-range", id: `${pre}-pop-range`, min: 0, max: FREE_MAX, step: 1 });
  const title = el("label", { className: `${cls}-pop-title`, htmlFor: `${pre}-pop-number` });
  const node = set(el("div", { className: `${cls}-pop`, id: `${pre}-pop`, hidden: true }, [title, number, range]), { role: "dialog" });
  let owner = null;

  const close = (refocus = false) => {
    if (!owner) return;
    const dial = owner.dial;
    owner = null;
    node.hidden = true;
    if (refocus) dial.focus();
  };
  const commit = raw => {
    if (!owner || raw === "" || !Number.isFinite(Number(raw))) return;
    const v = clamp(Math.round(Number(raw)), Number(number.min), Number(number.max));
    number.value = String(v);
    range.value = String(v);
    window.ui?.syncRange?.(range);
    owner.set(v);
  };
  number.addEventListener("input", () => commit(number.value));
  range.addEventListener("input", () => commit(range.value));
  node.addEventListener("keydown", e => {
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(true); }
    if (e.key === "Enter") { e.preventDefault(); close(true); }
  });
  node.addEventListener("focusout", e => {
    if (owner && !node.contains(e.relatedTarget) && e.relatedTarget !== owner.dial) close();
  });
  document.addEventListener("pointerdown", e => {
    if (owner && !node.contains(e.target) && !owner.dial.contains(e.target)) close();
  });

  return {
    node,
    get owner() { return owner?.dial ?? null; },
    close,
    /** Opens beside `dial`, or closes when it already is open there. */
    toggle(dial, { label, value, set: setValue, min = 0, max = FREE_MAX }) {
      if (owner?.dial === dial) { close(true); return; }
      owner = { dial, set: setValue };
      title.textContent = label;
      node.setAttribute("aria-label", t("panel.set", { label }));
      range.setAttribute("aria-label", t("panel.slider", { label }));
      for (const input of [number, range]) { input.min = String(min); input.max = String(max); }
      number.inputMode = min < 0 ? "text" : "numeric";   // the number pad of a phone may have no minus
      number.value = String(value);
      range.value = String(value);
      node.hidden = false;
      window.ui?.syncRange?.(range);
      const body = node.parentElement.getBoundingClientRect();
      const d = dial.getBoundingClientRect();
      const w = node.offsetWidth;
      const h = node.offsetHeight;
      const gap = 8;
      const below = d.bottom - body.top + gap;
      node.style.left = `${clamp(d.left + d.width / 2 - body.left - w / 2, gap, body.width - w - gap)}px`;
      node.style.top = `${below + h > body.height ? Math.max(gap, d.top - body.top - h - gap) : below}px`;
      number.focus();
      number.select();
    },
    /** The value changed from the knob itself while the panel is open. */
    sync(dial, value) {
      if (owner?.dial !== dial) return;
      number.value = String(value);
      range.value = String(value);
      window.ui?.syncRange?.(range);
    },
  };
}

/*
 * The dials below take the drawing they sit in: `pre` starts their ids, `cls` their classes, `popup` is its
 * valuePopup, `restings` collects the dials that rest at a fixed angle while the device is off (`powered()`,
 * `offAngle` by control id).
 */

/** Endless encoder with clicks: 24 per turn, one message `{kind: "encoder", index, delta}` per click. */
export function endlessDial({ pre, cls }, c, send) {
  const dial = set(el("div", { className: `${cls}-dial ${cls}-encoder ${cls}-endless`, id: `${pre}-${c.id}`, tabIndex: 0 }, [el("span", { className: `${cls}-mark` })]), {
    role: "spinbutton", "aria-label": c.label, "aria-valuetext": t("panel.endless"),
  });
  let turned = 0;
  const click = direction => {
    turned += direction;
    dial.style.setProperty(`--${cls}-angle`, String(turned * DETENT_DEG));
    send({ kind: "encoder", index: c.index, delta: direction });
  };
  const drag = new Accumulator(DRAG_PX_PER_DETENT);
  const wheel = new WheelGovernor(WHEEL_PX_PER_DETENT);
  dialPointer(dial, {
    onDrag: dy => { const n = drag.add(dy); for (let i = 0; i < Math.abs(n); i++) click(Math.sign(n)); },
    onWheel: (px, now) => { const n = wheel.step(px, now); if (n) click(n); },
  });
  dial.addEventListener("pointerdown", () => drag.reset());
  dial.addEventListener("keydown", e => {
    const d = { ArrowUp: 1, ArrowRight: 1, ArrowDown: -1, ArrowLeft: -1 }[e.key];
    if (d) { e.preventDefault(); click(d); }
  });
  return labelled(dial, c.label, cls);
}

/**
 * A control that runs from 0 to 127 without clicks. `emit(value, before)`
 * says what changed; `center` makes it catch briefly in the middle. `bind` gets the function that puts the
 * control on another scale where it stands, `{center, min, max, value}`; that emits nothing. `follow` gets
 * `get`, where the control stands, and `put`, which puts it where a real device's knob stands; that emits nothing either.
 */
export function freeControl({ pre, cls, popup, restings, powered, offAngle }, c, { center = null, min = 0, max = FREE_MAX, start = FREE_CENTER, emit, popupEnabled = true, bind = null, follow = null }) {
  let value = start;
  let position = value;
  // The marker leaves its resting angle only once a real value exists: the user turned the knob.
  let known = false;
  const dial = set(el("div", { className: `${cls}-dial ${cls}-free`, id: `${pre}-${c.id}`, tabIndex: 0 }, [el("span", { className: `${cls}-mark` })]), {
    role: "slider", "aria-label": c.label, "aria-valuemin": min, "aria-valuemax": max,
  });
  const show = () => {
    dial.setAttribute("aria-valuenow", String(value));
    dial.style.setProperty(`--${cls}-angle`, String((!powered() || !known) && c.id in offAngle ? offAngle[c.id] : angleOfValue(value, min, max)));
    popup.sync(dial, value);
  };
  restings.push(show);
  bind?.(scale => {
    ({ center, min, max, value } = scale);
    position = value;
    dial.setAttribute("aria-valuemin", String(min));
    dial.setAttribute("aria-valuemax", String(max));
    if (popup.owner === dial) popup.close();
    show();
  });
  follow?.({
    get: () => ({ value, known }),
    put(next, turned = true) {
      known = turned;
      value = position = clamp(next, min, max);
      show();
    },
  });
  const land = next => {
    known = true;
    const before = value;
    value = clamp(next, min, max);
    show();
    if (value !== before) emit(value, before);
  };
  const move = units => {
    position = clamp(position + units, min, max);
    land(center === null ? Math.round(position) : withCatch(position, center, CATCH_UNITS, min, max));
  };
  const to = v => { position = v; land(v); };
  const toggle = () => popup.toggle(dial, { label: c.label, value, set: to, min, max });
  dialPointer(dial, {
    onDrag: dy => move(dy * (max - min) / DRAG_PX_FULL_RANGE),
    onWheel: px => move(-clamp(px, -200, 200) * (max - min) / WHEEL_PX_FULL_RANGE),
    onClick: popupEnabled ? toggle : null,
  });
  dial.addEventListener("pointerdown", () => { position = value; });
  dial.addEventListener("keydown", e => {
    const d = { ArrowUp: 1, ArrowRight: 1, ArrowDown: -1, ArrowLeft: -1, PageUp: 10, PageDown: -10 }[e.key];
    if (d) { e.preventDefault(); to(clamp(value + d, min, max)); return; }
    if (e.key === "Home") { e.preventDefault(); to(min); }
    if (e.key === "End") { e.preventDefault(); to(max); }
    if (popupEnabled && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); toggle(); }
  });
  show();
  return labelled(dial, c.label, cls);
}

/**
 * `prefix` starts the ids of the controls, so a second drawing on the page does not repeat them. With `volume`,
 * `{ value, onChange }` from 0 to FREE_MAX, the Volume knob turns: the firmware never hears of it, on the device either.
 */
export function devicePanel(send, { prefix = "cee-e2", volume = null } = {}) {
  const pre = prefix;
  let frontNode = null;
  let settled = null;
  const leds = new Map();
  // Knob markers rest at fixed positions while the device is off (KNOB_OFF_ANGLE).
  const restings = [];
  let powered = false;
  const onLed = (index, apply) => {
    if (!leds.has(index)) leds.set(index, []);
    leds.get(index).push(apply);
  };
  const popup = valuePopup(pre);

  const lightButton = (node, label) => v => {
    node.style.setProperty("--cee-e2-glow", String(v));
    node.dataset.lit = v >= 0.5 ? "on" : v > LIT ? "dim" : "off";
    node.setAttribute("aria-label", v > LIT ? t("panel.lit", { label }) : label);
  };

  // The transport keys carry the symbol printed on the device; the name is for the pointer and the screen reader.
  const SYMBOLS = { rec: ["rec", t("panel.rec")], stop: ["stop", "STOP"], play: ["play", t("panel.play")] };
  const button = c => {
    const symbol = SYMBOLS[c.id];
    const b = el("button", { type: "button", className: "cee-e2-btn", id: `${pre}-${c.id}` }, [
      symbol ? icon(symbol[0]) : el("span", { className: "cee-e2-label", textContent: c.label }),
    ]);
    const name = symbol ? symbol[1] : c.label;
    if (symbol) b.title = name;
    if (FIT.has(c.id)) b.classList.add("cee-e2-btn-fit");
    b.setAttribute("aria-label", name);
    b.dataset.index = String(c.index);
    b.dataset.lit = "off";
    if (c.id === "play") {
      // Two blue LEDs, no red: the whole key glows blue, as bright as both together.
      b.classList.add("cee-e2-btn-blue");
      const light = lightButton(b, name);
      const parts = [0, 0];
      [c.led, c.ledBlue].forEach((led, n) => onLed(led, v => { parts[n] = v; light(Math.min(1, parts[0] + parts[1])); }));
    } else if (c.ledBlue === undefined) onLed(c.led, lightButton(b, name));
    else {
      // Two LEDs in one key: blue in the upper part, red in the lower; the key itself stays dark.
      b.classList.add("cee-e2-btn-dots");
      const dot = color => {
        const d = el("span", { className: "cee-e2-led", ariaHidden: "true" });
        d.dataset.color = color;
        b.append(d);
        return d;
      };
      const blue = dot("blue");
      const red = dot("red");
      const light = lightButton(b, name);
      onLed(c.led, v => { red.style.setProperty("--cee-e2-glow", String(v)); light(Math.max(v, Number(blue.style.getPropertyValue("--cee-e2-glow")) || 0)); });
      onLed(c.ledBlue, v => { blue.style.setProperty("--cee-e2-glow", String(v)); light(Math.max(v, Number(red.style.getPropertyValue("--cee-e2-glow")) || 0)); });
    }
    if (c.id === "shift") {
      b.title = t("panel.shift");
      return shiftKey(b, down => send({ kind: "button", index: c.index, down }));
    }
    return holdable(b, down => send({ kind: "button", index: c.index, down }));
  };

  const front = { pre, cls: "cee-e2", popup, restings, powered: () => powered, offAngle: KNOB_OFF_ANGLE };
  const encoder = c => endlessDial(front, c, send);
  const freeDial = (c, options) => freeControl(front, c, options);

  /** By knob number: puts the drawing's knob where the real device's stands. */
  const followKnob = new Map();
  /** A potentiometer: the panel message carries the position itself. */
  const knob = (c, { signed = false } = {}) => freeDial(c, {
    ...(signed ? { center: 0, min: -SIGNED_MAX, max: SIGNED_MAX, start: 0 } : {}),
    follow: place => followKnob.set(c.index, { ...place, putRaw: raw => place.put(signed ? signedOf(raw) : raw >> 1) }),
    emit: value => send({ kind: "knob", index: c.index, value: signed ? rawOfSigned(value) : rawOf(value) }, `knob-${c.index}`),
  });

  /** CUTOFF turns like an encoder but runs free from 0 to 127: it sends the change since the last value. */
  const cutoff = c => {
    let pending = 0;
    let timer = null;
    const flush = () => {
      while (pending) {
        const delta = clamp(pending, -16, 16);
        pending -= delta;
        send({ kind: "encoder", index: c.index, delta });
      }
    };
    // The first change goes out at once, changes within the next 30 ms travel together.
    const closeWindow = () => { timer = null; if (pending) { flush(); timer = setTimeout(closeWindow, 30); } };
    const control = freeDial(c, {
      popupEnabled: false,
      emit: (value, before) => {
        pending += value - before;
        if (timer) return;
        flush();
        timer = setTimeout(closeWindow, 30);
      },
    });
    control.querySelector(".cee-e2-dial").classList.add("cee-e2-endless");
    return control;
  };

  const padFace = [];
  const pad = p => {
    const b = el("button", { type: "button", className: "cee-e2-pad", id: `${pre}-${p.id}` }, [
      el("span", { className: "cee-e2-label", textContent: p.label, ariaHidden: "true" }),
    ]);
    const face = { node: b, red: 0, blue: 0, name: t("panel.pad", { label: p.label }) };
    padFace.push(face);
    b.dataset.index = String(p.index);
    paintPad(face);
    onLed(p.ledRed, v => { face.red = v; paintPad(face); });
    onLed(p.ledBlue, v => { face.blue = v; paintPad(face); });
    return holdable(b, down => send(down ? { kind: "pad", index: p.index, down, velocity: 100 } : { kind: "pad", index: p.index, down }));
  };

  /**
   * Only the firmware's two LEDs light a pad. Pressing it lights nothing by itself: whether a press shows is up
   * to the firmware, and a plugin that swallows the press (korg.padHold) leaves the pad dark on the device too.
   */
  function paintPad(face) {
    const { red, blue } = face;
    const tone = red > 0 && blue > 0 ? "purple" : red > 0 ? "red" : blue > 0 ? "blue" : "off";
    face.node.dataset.tone = tone;
    face.node.style.setProperty("--cee-e2-glow", String(Math.max(red, blue)));
    face.node.style.setProperty("--cee-e2-red", String(red));
    face.node.style.setProperty("--cee-e2-blue", String(blue));
    const state = { off: null, red: "panel.pad.red", blue: "panel.pad.blue", purple: "panel.pad.redBlue" }[tone];
    face.node.setAttribute("aria-label", state ? t(state, { name: face.name }) : face.name);
  }

  const touchpad = () => {
    const area = set(el("div", { className: "cee-e2-touchpad", id: `${pre}-touchpad`, tabIndex: 0 }, [el("span", { className: "cee-e2-touchpoint" })]), {
      role: "application", "aria-label": t("panel.touchpad"),
    });
    let touching = false;
    let x = TOUCHPAD_MAX / 2, y = TOUCHPAD_MAX / 2;
    const place = () => {
      area.style.setProperty("--cee-e2-x", String(x / TOUCHPAD_MAX));
      area.style.setProperty("--cee-e2-y", String(1 - y / TOUCHPAD_MAX));
    };
    const at = e => {
      const r = area.getBoundingClientRect();
      x = Math.round(Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)) * TOUCHPAD_MAX);
      y = Math.round(Math.max(0, Math.min(1, 1 - (e.clientY - r.top) / r.height)) * TOUCHPAD_MAX);
      place();
    };
    const start = () => { touching = true; area.dataset.down = "true"; send({ kind: "touch", x, y, down: true }); };
    const move = () => send({ kind: "touch", x, y }, "touch");
    const end = () => {
      if (!touching) return;
      touching = false;
      area.dataset.down = "false";
      send({ kind: "touch", down: false });
    };
    area.addEventListener("pointerdown", e => {
      if (e.button !== 0) return;
      e.preventDefault();
      area.setPointerCapture?.(e.pointerId);
      area.focus();
      at(e);
      start();
    });
    area.addEventListener("pointermove", e => { if (touching) { at(e); move(); } });
    for (const ev of ["pointerup", "pointercancel", "lostpointercapture"]) area.addEventListener(ev, end);
    const STEP = 32;
    area.addEventListener("keydown", e => {
      if (e.key === " " || e.key === "Enter") { e.preventDefault(); if (!e.repeat && !touching) start(); return; }
      const d = { ArrowLeft: [-STEP, 0], ArrowRight: [STEP, 0], ArrowUp: [0, STEP], ArrowDown: [0, -STEP] }[e.key];
      if (!d) return;
      e.preventDefault();
      x = Math.max(0, Math.min(TOUCHPAD_MAX, x + d[0]));
      y = Math.max(0, Math.min(TOUCHPAD_MAX, y + d[1]));
      place();
      if (touching) move();
    });
    area.addEventListener("keyup", e => { if (e.key === " " || e.key === "Enter") end(); });
    area.addEventListener("blur", end);
    place();
    return area;
  };

  // The real device has no power switch on its front, so this one sits in the drawing, left of the Volume knob.
  const power = holdable(el("button", { type: "button", className: "btn icon cee-e2-power", id: `${pre}-power`, title: t("panel.power.hint") }), down => send({ kind: "power", down }));
  power.setAttribute("aria-label", t("panel.power"));

  // Positions in a 1200 x 700 space, the layout of the device front
  // (from the prototype accepted on 2026-10-09). CSS scales the space.
  const at = (node, x, y, w, h) => {
    node.classList.add("cee-e2-at");
    node.style.cssText += `--x:${x};--y:${y};--w:${w};--h:${h}`;
    return node;
  };
  // Volume and Input Level are not wired to the firmware; without a sound to turn they rest at 0.
  const dummy = (x, y, w, h, label, id) => at(set(el("span", { className: "cee-e2-control" }, [
    el("span", { className: "cee-e2-label", textContent: label }),
    el("span", { className: "cee-e2-dial cee-e2-fixed", style: `--cee-e2-angle:${KNOB_OFF_ANGLE[id]}` }, [el("span", { className: "cee-e2-mark" })]),
  ]), { "aria-hidden": "true" }), x, y, w, h);
  // `end`: the title ends at the frame's right edge instead of being centred, for the frame next to the case edge.
  const section = (name, x, w, end = false) => at(set(el("span", { className: "cee-e2-section" }, name ? [el("span", { className: end ? "cee-e2-section-name cee-e2-section-name-end" : "cee-e2-section-name", textContent: name })] : []), { "aria-hidden": "true" }), x, 146, w, 230);
  const volumeKnob = () => {
    const control = freeDial({ id: "volume", label: "Volume" }, { start: volume.value, follow: ({ put }) => put(volume.value), emit: volume.onChange });
    control.id = `${pre}-volume-control`;
    return control;
  };
  const PAD_SLOTS = [378, 465, 551, 637, 733, 819, 905, 992];

  return {
    build(lcd) {
      const root = set(el("div", { className: "cee-e2", id: pre, "data-power": "off" }), { role: "group", "aria-label": t("panel.device") });
      const pads = PADS.map(pad);
      pads.forEach((node, n) => at(node, PAD_SLOTS[n % 8], n < 8 ? 433 : 520, 76, 75));
      const body = el("div", { className: "cee-e2-body" }, [
        at(power, 135, 115, 44, 44),
        at(set(el("span", { className: "cee-e2-label cee-e2-power-label" }, [icon("power")]), { "aria-hidden": "true" }), 135, 101, 44, 12),
        volume ? at(volumeKnob(), 216, 113, 46, 49) : dummy(216, 113, 46, 49, "Volume", "volume"),
        dummy(285, 113, 47, 49, "Input Level", "inputLevel"),
        at(el("div", { className: "cee-e2-screen" }, [lcd]), 135, 175, 210, 125),
        section("Sample", 488, 96), section("Filter", 586, 160), section("Modulation", 748, 90), section("", 840, 154), section("Insert Fx", 996, 88, true),
        at(encoder(E.value), 400, 177, 61, 62),
        at(encoder(E.osc), 507, 178, 57, 60),
        at(cutoff(E.cutoff), 633, 178, 58, 60),
        at(encoder(E.modType), 764, 178, 59, 60),
        at(knob(K.level), 852, 185, 48, 48),
        at(knob(K.pan, { signed: true }), 934, 185, 48, 48),
        at(encoder(E.ifxType), 1010, 178, 61, 60),
        at(knob(K.pitch, { signed: true }), 511, 257, 48, 48),
        at(knob(K.resonance), 597, 257, 48, 48),
        at(knob(K.egInt, { signed: true }), 681, 257, 48, 48),
        at(knob(K.modDepth), 768, 257, 48, 48),
        at(knob(K.attack), 853, 257, 48, 48),
        at(knob(K.decay), 934, 257, 48, 48),
        at(knob(K.ifxEdit), 1017, 257, 48, 48),
        at(knob(K.oscEdit), 511, 322, 48, 48),
        at(knob(K.modSpeed), 769, 322, 48, 48),
        at(button(B.editLeft), 380, 263, 48, 24), at(button(B.editRight), 432, 263, 48, 24),
        at(button(B.menu), 380, 300, 48, 24), at(button(B.exit), 432, 300, 48, 24),
        at(button(B.shift), 380, 339, 48, 25), at(button(B.write), 432, 339, 48, 25),
        at(button(B.rec), 138, 327, 47, 49), at(button(B.stop), 189, 327, 48, 49),
        at(button(B.play), 241, 327, 49, 49), at(button(B.tap), 294, 327, 46, 49),
        at(button(B.gateArp), 138, 386, 43, 25), at(button(B.touchScale), 184, 386, 56, 25),
        at(button(B.masterFx), 243, 386, 48, 25), at(button(B.mfxHold), 294, 386, 46, 25),
        at(button(B.lpf), 592, 335, 48, 27), at(button(B.hpf), 642, 335, 48, 27), at(button(B.bpf), 692, 335, 48, 27),
        at(button(B.mfxSend), 853, 335, 48, 27), at(button(B.ampEg), 934, 335, 48, 27), at(button(B.ifxOn), 1013, 335, 52, 27),
        at(button(B.partDec), 380, 385, 48, 25), at(button(B.partInc), 432, 385, 49, 25),
        at(button(B.partMute), 484, 385, 48, 25), at(button(B.partErase), 536, 385, 49, 25),
        at(button(B.trigger), 587, 385, 48, 25), at(button(B.sequencer), 638, 385, 49, 25),
        at(button(B.keyboard), 690, 385, 50, 25), at(button(B.chord), 741, 385, 48, 25),
        at(button(B.stepJump), 792, 385, 49, 25), at(button(B.patternSet), 844, 385, 49, 25),
        at(button(B.bar1), 935, 385, 26, 38), at(button(B.bar2), 969, 385, 26, 38),
        at(button(B.bar3), 1003, 385, 26, 38), at(button(B.bar4), 1036, 385, 26, 38),
        at(touchpad(), 139, 435, 200, 159),
        ...pads,
        popup.node,
      ]);
      root.append(el("div", { className: "cee-e2-viewport" }, [body]));
      frontNode = root;
      return root;
    },
    /**
     * LED brightness from the firmware, 0 to 255. Unlisted LEDs keep their state. The pads and the other PWM LEDs
     * show the panel controller's linear duty cycle, the LEDs of LED_ON_OFF are fully on from 1
     * (docs/hintergrund/panel-controller.md); a pad keeps its colour at any value from 1.
     */
    showLeds(state, replace = false) {
      if (replace) for (const applies of leds.values()) for (const apply of applies) apply(0);
      for (const [i, v] of Object.entries(state)) {
        const level = LED_ON_OFF.has(Number(i)) ? (v > 0 ? 1 : 0) : v / 255;
        for (const apply of leds.get(Number(i)) || []) apply(level);
      }
    },
    /** The knobs of a real device, number to raw value; the ones not listed stay. */
    turnKnobs(knobs) {
      for (const [index, raw] of Object.entries(knobs)) followKnob.get(Number(index))?.putRaw(raw);
    },
    /** Where every knob stands and whether it was turned, for putKnobs. */
    knobs: () => new Map([...followKnob].map(([index, place]) => [index, place.get()])),
    putKnobs(knobs) {
      for (const [index, { value, known }] of knobs) followKnob.get(index).put(value, known);
    },
    /** The display and the controls only mean something while the firmware runs. */
    setPower(on) {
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
