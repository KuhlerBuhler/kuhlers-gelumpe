import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import {
  KEYS, LEDS, DARK_LEDS, KNOBS, ANALOG, DIAL, POWER, EFFECT_SWITCH, EFFECTS, SYMBOLS, PART_BARS, BAR_GROUPS, MODE_PAGES, STEP_GROUPS, ledOf, effectStep, KNOB_MAX, SIGNED_MAX, knobRaw, knobShown,
  KNOB_OFF_ANGLE, KNOB_RELEASED, RIBBON_TOUCHED_MAX,
} from "../data/panel-esx.mjs";
import { SPACE, PARTS, KEY_PLACES, KNOB_PLACES, POWER_PLACE, SCREEN_PLACE } from "../site/app/esx-layout.mjs";

const measured = evidence => {
  const m = /^measure:(\d{4}-\d{2}-\d{2})\/([a-z0-9-]+)$/.exec(evidence);
  return m && existsSync(new URL(`../docs/messungen/${m[1]}-${m[2]}.md`, import.meta.url));
};

const unique = (list, key) => assert.equal(new Set(list.map(key)).size, list.length, "twice");

// The numbers of the measurement (docs/messungen/2026-12-02-esx-front.md): 84 matrix points in rows 0 to 13, of them
// 69 keys the OS numbers; 104 LED places, of them 97 the OS drives.
const KEY_COUNT = 69;
const LED_COUNT = 97;

test("every control, LED and display symbol of the ESX-1 has evidence with a file in docs/messungen", () => {
  for (const c of [...KEYS, ...LEDS, ...KNOBS, ...ANALOG, DIAL, POWER, EFFECT_SWITCH, ...SYMBOLS, ...PART_BARS]) {
    assert.ok(["measured", "derived"].includes(c.source), c.id);
    assert.ok(measured(c.evidence), `${c.id}: ${c.evidence}`);
  }
  for (const list of [KEYS, LEDS, KNOBS, [...SYMBOLS, ...PART_BARS]]) unique(list, c => c.id);
});

test("every matrix key the OS uses is placed once, in rows 0 to 13 and columns 0 to 5", () => {
  assert.equal(KEYS.length, KEY_COUNT);
  unique(KEYS, k => `${k.row},${k.column}`);
  for (const k of KEYS) assert.ok(k.row >= 0 && k.row <= 13 && k.column >= 0 && k.column <= 5, k.id);
  // The points without a key: no number in the OS, nothing in the panel test (6,0 and 6,1 are for the bootloader only).
  const none = ["1,0", "3,0", "3,1", "4,0", "4,1", "5,0", "5,1", "6,0", "6,1", "10,0", "10,1", "12,0", "12,1", "13,0", "13,1"];
  assert.equal(none.length + KEYS.length, 14 * 6);
  for (const k of KEYS) assert.ok(!none.includes(`${k.row},${k.column}`), k.id);
  // The step keys: odd steps in column 5, even ones in column 4 of rows 0 to 7.
  for (let n = 1; n <= 16; n++) {
    const step = KEYS.find(k => k.id === `step${n}`);
    assert.deepEqual([step.row, step.column], [(n - 1) >> 1, n % 2 ? 5 : 4], `step ${n}`);
    assert.deepEqual(step.leds, [ledOf(5 + ((n - 1) >> 1), n % 2 ? 6 : 7)], `step ${n} LED`);
  }
});

test("every LED the OS drives belongs to one key or stands beside one, and the dark places to none", () => {
  const all = [...KEYS.flatMap(k => k.leds), ...LEDS.map(l => l.led)];
  assert.equal(all.length, LED_COUNT);
  assert.equal(new Set(all).size, LED_COUNT, "an LED belongs to one control");
  for (const n of all) assert.ok(n >= 0 && n < 13 * 8, `LED ${n} outside the 13 rows`);
  assert.equal(DARK_LEDS.length + LED_COUNT, 13 * 8);
  for (const n of DARK_LEDS) assert.ok(!all.includes(n), `LED ${n} is never driven`);
  const ids = new Set(KEYS.map(k => k.id));
  for (const l of LEDS) assert.ok(ids.has(l.near), `${l.id} stands beside ${l.near}`);
  assert.deepEqual(KEYS.find(k => k.id === "play").leds, [ledOf(5, 3), ledOf(7, 3), ledOf(6, 3)], "PLAY has three LEDs");
});

test("the knobs sit on the 14 used inputs of the A/D converter, the effect switch has 16 printed names", () => {
  unique(KNOBS, k => k.index);
  for (const k of KNOBS) assert.equal(k.index, k.group * 4 + k.channel, k.id);
  assert.deepEqual(KNOBS.map(k => k.index).sort((a, b) => a - b), Array.from({ length: 14 }, (_, n) => n), "(3,2) and (3,3) are unused");
  assert.equal(KNOBS.find(k => k.kind === "ribbon").index, 6);
  assert.ok(RIBBON_TOUCHED_MAX < KNOB_RELEASED && RIBBON_TOUCHED_MAX >> 4 <= 52, "a touched ribbon never reads as let go");
  assert.equal(EFFECTS.length, 16);
  assert.equal(new Set(EFFECTS).size, 16);
  assert.equal(effectStep(8), 0, "FX type 8, TALKING MOD, points up");
  assert.equal(EFFECTS[8], "TALKING MOD");
  assert.equal(effectStep(0), 8, "REVERB points down");
  for (const a of ANALOG) assert.equal(KNOB_OFF_ANGLE[a.id], -135, `${a.id} rests at its left stop`);
});

test("what is printed on and beside the controls stands in the measurement page", () => {
  const page = readFileSync(new URL("../docs/messungen/2026-12-02-esx-front.md", import.meta.url), "utf8");
  for (const k of KEYS) if (k.alt) assert.ok(page.includes(k.alt), `${k.id}: ${k.alt}`);
  for (const name of EFFECTS) assert.ok(page.includes(name), name);
  for (const k of KEYS) if (k.print) assert.ok(page.includes(k.print), `${k.id}: ${k.print}`);
  for (const [id, names] of Object.entries(MODE_PAGES)) assert.ok(page.includes(`| ${KEYS.find(k => k.id === id).label} | ${names.join(", ")} |`), id);
  assert.ok(page.includes(STEP_GROUPS.map(([name]) => name).join(", ")));
  for (const k of KNOBS) if (k.ends) assert.ok(page.includes(k.ends.join(" und ")), k.id);
  for (const [name] of BAR_GROUPS) assert.ok(page.includes(name), name);
  // Beside these the front has a shape or a line instead of a name (panel-esx.mjs).
  const drawn = /^(green|red)\d$|^chain|^mod|^ampEg/;
  for (const l of LEDS) if (!drawn.test(l.id)) assert.ok(page.includes(l.label), `${l.id}: ${l.label}`);
  const dark = KEYS.filter(k => k.dark).map(k => k.label);
  assert.ok(page.includes(`dunkel sind ${dark.join(", ")}`), `the dark step keys ${dark}`);
});

test("the display symbols are dots of CGRAM bytes 0 to 14, each used once, one bar per part", () => {
  unique([...SYMBOLS, ...PART_BARS], s => `${s.row},${s.bit}`);
  for (const s of [...SYMBOLS, ...PART_BARS]) assert.ok(s.row >= 0 && s.row < 15 && s.bit >= 0 && s.bit < 5, s.id);
  assert.equal(PART_BARS.length, 15);
  // SLICE and AUDIO IN, the last two, stand outside the brackets.
  assert.equal(BAR_GROUPS.reduce((sum, [, bars]) => sum + bars, 0), PART_BARS.length - 2);
  const parts = new Set(KEYS.map(k => k.id));
  for (const bar of PART_BARS) assert.ok(parts.has(bar.part) && bar.bit === 0, bar.id);
});

test("a knob sends the number of the converter at which the OS shows the number on the page", () => {
  assert.deepEqual(KNOBS.filter(k => k.signed).map(k => k.id).sort(), ["depth", "egInt", "pan", "pitch"]);
  const cutoff = KNOBS.find(k => k.id === "cutoff");
  const egInt = KNOBS.find(k => k.id === "egInt");
  assert.deepEqual([0, 1, 64, 126, 127].map(v => knobRaw(cutoff, v)), [0, 22, 514, 998, KNOB_MAX]);
  assert.deepEqual([-SIGNED_MAX, -62, -1, 0, 1, 62, SIGNED_MAX].map(v => knobRaw(egInt, v)), [0, 27, 430, 512, 597, 1000, KNOB_MAX]);
  for (let n = 0; n <= 127; n++) assert.equal(knobShown(cutoff, knobRaw(cutoff, n)), n);
  for (let n = -SIGNED_MAX; n <= SIGNED_MAX; n++) assert.equal(knobShown(egInt, knobRaw(egInt, n)), n);
  assert.deepEqual(KNOBS.filter(k => k.glide).map(k => k.id), ["pitch"]);
  const glide = { glide: true };
  assert.deepEqual([0, 1, 63, 64, 65, 126, 127].map(v => knobRaw(glide, v)), [0, 20, 430, 512, 597, 1000, KNOB_MAX]);
  assert.deepEqual([-SIGNED_MAX, -1, 0, 1, SIGNED_MAX].map(v => knobShown(glide, knobRaw(egInt, v))), [0, 63, 64, 65, 127]);
});

test("the drawing places every key, LED beside a key, knob, analog knob and display symbol of the table", () => {
  const drawing = readFileSync(new URL("../site/app/panel-esx.mjs", import.meta.url), "utf8");
  assert.deepEqual(Object.keys(KEY_PLACES).sort(), KEYS.map(k => k.id).sort());
  assert.deepEqual(Object.keys(KNOB_PLACES).sort(), [...KNOBS, ...ANALOG, DIAL, EFFECT_SWITCH].map(k => k.id).sort());
  // Every id is named where the front is built; the part keys come from PARTS, the step keys and the two select rows of eight from a loop.
  const loops = { step: [16, /keyAt\(`step\$\{n \+ 1\}`/], green: [8, /lamp\(L\[`green\$\{n \+ 1\}`\]/], red: [8, /lamp\(L\[`red\$\{n \+ 1\}`\]/] };
  const looped = id => Object.entries(loops).some(([name, [count, re]]) => new RegExp(`^${name}(\\d+)$`).test(id)
    && Number(id.slice(name.length)) <= count && re.test(drawing) && new RegExp(`length: ${count} \\}`).test(drawing));
  const built = drawing.slice(drawing.indexOf("build(lcd)"));
  const named = (id, table) => built.includes(`"${id}"`) || new RegExp(`\\b${table}\\.${id}\\b`).test(built);
  for (const k of KEYS) assert.ok(named(k.id, "K") || PARTS.includes(k.id) || looped(k.id), `key ${k.id} missing`);
  assert.match(built, /PARTS\.flatMap\(id => keyAt\(id/);
  for (const l of LEDS) assert.ok(named(l.id, "L") || looped(l.id), `LED ${l.id} missing`);
  for (const k of KNOBS) assert.ok(named(k.id, "N"), `knob ${k.id} missing`);
  for (const a of ANALOG) assert.ok(named(a.id, "A"), `analog knob ${a.id} missing`);
  for (const s of SYMBOLS) assert.ok(named(s.id, "S"), `symbol ${s.id} missing`);
  assert.match(built, /PART_BARS\.map\(bar\)/);
  assert.match(built, /effectSwitch\(\)/);
  assert.match(built, /endlessDial\(front, DIAL, send\)/);
});

test("no key, knob or display lies over another, and all of them lie on the drawing", () => {
  const places = Object.entries({ ...KEY_PLACES, ...KNOB_PLACES, screen: SCREEN_PLACE });
  for (const [id, [x, y, w, h]] of places) assert.ok(x >= 0 && y >= 0 && x + w <= SPACE.width && y + h <= SPACE.height, id);
  assert.ok(POWER_PLACE[1] < 0 && POWER_PLACE[1] + POWER_PLACE[3] > 0, "the power switch stands out over the upper edge");
  places.push(["power", POWER_PLACE]);
  places.forEach(([id, [x, y, w, h]], n) => {
    for (const [other, [x2, y2, w2, h2]] of places.slice(n + 1)) {
      assert.ok(x + w <= x2 || x2 + w2 <= x || y + h <= y2 || y2 + h2 <= y, `${id} and ${other}`);
    }
  });
});
