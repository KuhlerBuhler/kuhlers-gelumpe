import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { API_VERSION, PATTERN_MOTION, PATTERN_PARTS } from "../data/script/contract.mjs";
import globalMap from "../data/map/global.mjs";
import { OBJECTS, OBJECT_BY_PATH, OBJECT_BASES, INFO, STATE_WORDS, FLAGS2_INVERT, objectChildren } from "../data/script/objects.mjs";
import { PROPERTY_BY_PATH } from "../data/script/properties.mjs";
import { compile, formatError } from "../src/script/compiler.mjs";
import { decodeBlob } from "../src/script/blob.mjs";
import { SimDevice } from "../src/script/sim.mjs";
import { asmInclude } from "../src/script/arm-tables.mjs";

// The object tree of API 10 (data/script/objects.mjs, thoughts plan 2026-10-28-plugin-api-objektbaum, phase 2).
const INTENSITY = "korg.menu.blech.customizations.display.intensity";
const build = source => {
  const result = compile(source, { name: "objects" });
  assert.ok(result.ok, result.errors?.map(formatError).join("\n"));
  return result.blob;
};
const refused = source => {
  const result = compile(source, { name: "objects" });
  assert.equal(result.ok, false);
  return result.errors.map(e => e.message).join("\n");
};
const run = source => {
  const device = new SimDevice();
  assert.ok(device.load(build(source)).ok);
  device.frame();
  device.frame();
  return device;
};
const stored = (device, slot) => device.runtime.scripts[0].store.values[slot];

test("ids are unique and dense, every leaf is a property with its range, an action is none", () => {
  assert.deepEqual(OBJECTS.map(o => o.id), OBJECTS.map((_, i) => i));
  for (const o of OBJECTS) {
    if (o.action) {
      assert.equal(PROPERTY_BY_PATH.get(o.path), undefined, o.path);
      assert.ok(o.write, o.path);
      continue;
    }
    const prop = PROPERTY_BY_PATH.get(o.path);
    assert.ok(prop, o.path);
    assert.deepEqual(prop.read, ["korg.get", [o.id, -1]]);
    assert.deepEqual(prop.write, o.write ? ["korg.set", [o.id, -1, "value"]] : null);
    assert.deepEqual(prop.range, [o.min, o.max]);
    assert.ok(o.min <= o.factory && o.factory <= o.max, o.path);
    assert.ok(o.since >= 10 && o.since <= API_VERSION, o.path);
  }
});

test("the INTENSITY leaf sits where the menu keeps it", () => {
  const menu = readFileSync(new URL("../tools/patch/script_menu.s", import.meta.url), "utf8");
  const at = parseInt(menu.match(/^\.equ MX_INTENS, (-?0x[0-9A-Fa-f]+)/m)[1], 16);
  assert.equal(OBJECT_BY_PATH.get(INTENSITY).offset, at);
});

test("the include carries one row of constants per leaf", () => {
  const equ = Object.fromEntries([...asmInclude().matchAll(/^\.equ (OBJ_\w+), (\S+)$/gm)].map(m => [m[1], Number(m[2])]));
  assert.equal(equ.OBJ_COUNT, OBJECTS.length);
  for (const o of OBJECTS) {
    assert.equal(equ[`OBJ_${o.id}_MIN`], o.min);
    assert.equal(equ[`OBJ_${o.id}_MAX`], o.max);
    assert.equal(equ[`OBJ_${o.id}_OFFSET`], o.offset);
  }
});

test("a path reads and sets through korg.get and korg.set and needs API 10", () => {
  const blob = build(`korg.onEvent("ready", () => { ${INTENSITY} = 3; korg.store.set(0, ${INTENSITY}); });`);
  assert.equal(decodeBlob(blob).header.apiVersion, 10);
  const device = run(`korg.onEvent("ready", () => { ${INTENSITY} = 3; korg.store.set(0, ${INTENSITY}); ${INTENSITY} += 2; korg.store.set(1, ${INTENSITY}); });`);
  assert.equal(stored(device, 0), 3);
  assert.equal(stored(device, 1), 5);
  assert.equal(device.hardware.objects[0], 5);
});

test("a value outside the range is clamped and counted at run time", () => {
  const device = run(`let v = 40; korg.onEvent("ready", () => { ${INTENSITY} = v; korg.store.set(0, ${INTENSITY}); v = -3; ${INTENSITY} = v; korg.store.set(1, ${INTENSITY}); korg.store.set(2, korg.system.repairs); });`);
  assert.deepEqual([stored(device, 0), stored(device, 1), stored(device, 2)], [15, 0, 2]);
});

test("the compiler refuses an unknown path, a read-only leaf and a known value outside the range", () => {
  assert.match(refused(`korg.onEvent("ready", () => { korg.menu.blech.customizations.display.intensitty = 1; });`),
    /korg\.menu\.blech\.customizations\.display\.intensitty.*intensity/);
  assert.match(refused(`korg.onEvent("ready", () => { korg.menu.blech.custom = 1; });`), /customizations/);
  assert.match(refused(`korg.onEvent("ready", () => { korg.system.repairs = 0; });`), /korg\.system\.repairs/);
  assert.match(refused(`korg.onEvent("ready", () => { ${INTENSITY} = 300; });`), /0.*15.*300/);
  assert.match(refused(`korg.onEvent("ready", () => { ${INTENSITY} = -1; });`), /-1/);
  assert.ok(build(`korg.onEvent("ready", () => { ${INTENSITY} = 15; });`));
});

test("the children of a branch are what error messages and the editor list", () => {
  assert.deepEqual(objectChildren("korg.menu.blech"), ["customizations", "features", "write"]);
  assert.deepEqual(objectChildren("korg.menu.blech.customizations"), ["display", "led", "padColor", "powerSave"]);
  assert.deepEqual(objectChildren("korg.menu.blech.customizations.display"), ["intensity", "red", "green", "blue", "invert", "loadMeter"]);
  assert.deepEqual(objectChildren("korg.menu.blech.customizations.led.meter"), ["still", "low", "mid", "loud"]);
  assert.deepEqual(objectChildren(INTENSITY), []);
});

test("all plugin docs list every leaf with its range", () => {
  for (const [file, to] of [["docs/plugins.md", "bis"], ["docs/plugins.en.md", "to"], ["docs/plugins.fr.md", "à"]]) {
    const doc = readFileSync(new URL(`../${file}`, import.meta.url), "utf8");
    for (const o of OBJECTS) {
      const row = doc.split("\n").find(l => l.startsWith(`| \`${o.path}${o.action ? "()" : ""}\``));
      assert.ok(row, `${file}: ${o.path}`);
      if (o.action) continue;
      assert.match(row, new RegExp(`${o.min}( \\([^)]*\\))? ${to} ${o.max}`), `${file}: ${o.path}`);
    }
  }
});

test("korg.system.keepAwake() is a call that sets its leaf to 1, and it takes no values", () => {
  const device = run(`korg.onEvent("ready", () => { korg.system.keepAwake(); korg.store.set(0, korg.system.testMode); });`);
  assert.equal(device.hardware.objects[OBJECT_BY_PATH.get("korg.system.keepAwake").id], 1);
  assert.equal(stored(device, 0), 0);
  assert.match(refused(`korg.onEvent("ready", () => { korg.system.keepAwake(1); });`), /korg\.system\.keepAwake/);
  assert.match(refused(`korg.onEvent("ready", () => { let x = korg.system.keepAwake; });`), /keepAwake/);
});

test("a plugin reads the test mode but cannot switch it; the remote runtime writes the byte the leaf reads", () => {
  assert.match(refused(`korg.onEvent("ready", () => { korg.system.testMode = 1; });`), /korg\.system\.testMode/);
  assert.equal(OBJECT_BY_PATH.get("korg.system.testMode").write, false);
  const remote = readFileSync(new URL("../tools/patch/script_remote.s", import.meta.url), "utf8");
  assert.match(remote, /ldr r0, =objects_test_mode\n    strb r2, \[r0\]\n    bl testmode_apply/);
  const objects = readFileSync(new URL("../tools/patch/script_objects.s", import.meta.url), "utf8");
  const state = objects.slice(objects.indexOf("objects_state:"));
  assert.ok(state.indexOf("objects_test_mode:") > 0 && OBJECT_BY_PATH.get("korg.system.testMode").offset === 4);
});

// API 17: every page of CUSTOMIZATION and FEATURES (phase 8 of the plan).
const MENU_S = readFileSync(new URL("../tools/patch/script_menu.s", import.meta.url), "utf8");
const signed = name => { const v = MENU_S.match(new RegExp(`^\\.equ ${name}, (-?)(0x[0-9A-Fa-f]+|\\d+)`, "m")); return (v[1] ? -1 : 1) * Number(v[2]); };

test("the leaves of the menu pages sit where the menu keeps them", () => {
  const at = {
    "customizations.display.red": "M_BL_R", "customizations.display.green": "M_BL_G", "customizations.display.blue": "M_BL_B",
    "customizations.display.invert": "M_INV", "customizations.led.mode": "M_LED_MODE",
    "customizations.led.red": "M_LED_R", "customizations.led.green": "M_LED_G", "customizations.led.blue": "M_LED_B",
    "customizations.powerSave.displayLight": "MX_SAVE", "features.mfx2": "M_SET_MFX",
    "features.patternConfirm": "M_PC", "features.tapMotion": "M_TM", "features.noteAssist": "M_NA", "features.initPattern": "IP_SLOT",
  };
  for (const [path, name] of Object.entries(at)) assert.equal(OBJECT_BY_PATH.get(`korg.menu.blech.${path}`).offset, signed(name), path);
  const meter = signed("MX_METER");
  ["still", "low", "mid", "loud"].forEach((zone, i) => assert.equal(OBJECT_BY_PATH.get(`korg.menu.blech.customizations.led.meter.${zone}`).offset, meter + i, zone));
  for (const [path, name] of [["features.patternConfirm", "PS_SETTING"], ["features.tapMotion", "TM_SETTING"], ["features.noteAssist", "NA_SETTING"]]) {
    assert.equal(OBJECT_BY_PATH.get(`korg.menu.blech.${path}`).mirror, signed(name), path);
  }
  assert.equal(OBJECT_BY_PATH.get("korg.menu.blech.features.lastPattern").offset, signed("LP_SETTING"));
  assert.equal(OBJECT_BY_PATH.get("korg.menu.blech.features.stereo1Pad").offset, signed("SP_SETTING"));
});

test("the range of a leaf is the range the page's dial runs through", () => {
  const meter = MENU_S.slice(MENU_S.indexOf("menu_slot_value:"), MENU_S.indexOf("menu_value_byte:"));
  assert.match(meter, /METER_RAINBOW[^\n]*\n[^]*METER_OFF/);
  const top = name => OBJECT_BY_PATH.get(`korg.menu.blech.customizations.led.meter.${name}`).max;
  assert.deepEqual(["still", "low", "mid", "loud"].map(top), [signed("METER_OFF"), 7, 7, signed("METER_RAINBOW")]);
  assert.equal(OBJECT_BY_PATH.get("korg.menu.blech.features.tapMotion").max, 2);
  assert.equal(OBJECT_BY_PATH.get("korg.menu.blech.features.initPattern").max, 250);
  assert.equal(OBJECT_BY_PATH.get("korg.menu.blech.customizations.powerSave.ledDimming").max, MENU_S.match(/^led_dim_code:[^]*?\.byte ([^\n]+)/m)[1].split(",").length - 1);
});

test("the bases of the table are the ones script_objects.s knows by number", () => {
  const objects = readFileSync(new URL("../tools/patch/script_objects.s", import.meta.url), "utf8");
  for (const [name, base] of [["OBJ_BASE_ABS", "abs"], ["OBJ_BASE_GLOBAL", "global"], ["OBJ_BASE_PAD", "pad"], ["OBJ_BASE_INFO", "info"], ["OBJ_BASE_TOUCHPAD", "touchpad"], ["OBJ_BASE_MOTION", "motion"], ["OBJ_BASE_STATE", "state"], ["OBJ_BASE_FLAGS2", "flags2"], ["OBJ_BASE_TUBE", "tube"]]) {
    assert.equal(Number(objects.match(new RegExp(`^\\.equ ${name}, (\\d+)`, "m"))[1]), OBJECT_BASES.indexOf(base), name);
  }
  assert.equal(Number(objects.match(/^\.equ OBJ_FLAGS2_INVERT, (0x[0-9A-Fa-f]+)/m)[1]), FLAGS2_INVERT);
  assert.equal(Number(objects.match(/^\.equ STATE_POWER_SAVE, (\d+)/m)[1]), STATE_WORDS.powerSave);
  assert.equal(STATE_WORDS.idle, STATE_WORDS.powerSave + 1, "objects_state_own reads the stage for the word after powerSave");
  assert.equal(Number(objects.match(/^\.equ STATE_RECORD, (\d+)/m)[1]), STATE_WORDS.recordRunning);
  assert.deepEqual([STATE_WORDS.recordSeconds, STATE_WORDS.recordGaps], [STATE_WORDS.recordRunning + 1, STATE_WORDS.recordRunning + 2], "objects_state_record reads them in this order");
});

test("a plugin sets a page and the simulated device keeps it inside the range", () => {
  const P = "korg.menu.blech";
  const device = run(`let v = 9; korg.onEvent("ready", () => { ${P}.features.tapMotion = 2; ${P}.customizations.padColor.select = v; ${P}.customizations.led.meter.still = v + 3;
    korg.store.set(0, ${P}.features.tapMotion); korg.store.set(1, ${P}.customizations.padColor.select); korg.store.set(2, ${P}.customizations.led.meter.still); korg.store.set(3, ${P}.features.stereo1Pad); });`);
  assert.deepEqual([0, 1, 2, 3].map(i => stored(device, i)), [2, 2, 9, 1]);
});

test("korg.menu.blech.write() is a call without values and needs API 17", () => {
  const device = run(`korg.onEvent("ready", () => { korg.menu.blech.write(); });`);
  assert.equal(device.hardware.objects[OBJECT_BY_PATH.get("korg.menu.blech.write").id], 1);
  assert.match(refused(`korg.onEvent("ready", () => { korg.menu.blech.write(1); });`), /korg\.menu\.blech\.write/);
  assert.match(refused(`korg.onEvent("ready", () => { korg.menu.blech.write = 1; });`), /write/);
});

// korg.global.*: every known field of the Global map, API 20 (plan phase 6).
const GLOBAL = OBJECTS.filter(o => o.path.startsWith("korg.global."));

test("korg.global has a leaf for every known field of the map and none for the unknown runs or the markers", () => {
  const known = globalMap.fields.filter(f => f.range && f.source !== "unknown");
  assert.equal(GLOBAL.length, known.length);
  for (const f of known) {
    const leaf = GLOBAL.find(o => o.offset === f.where.offset + 4);
    assert.ok(leaf, f.id);
    assert.deepEqual([leaf.min, leaf.max], f.range, f.id);
  }
  assert.equal(GLOBAL.some(o => o.offset < 16 + 4 || o.offset > 43 + 4), false, "no byte of the unknown runs, nor GLST or GLED");
  assert.equal(new Set(GLOBAL.map(o => o.offset)).size, GLOBAL.length);
});

test("a Global leaf sits on the firmware's Global object, is stored, repaired to the nearest value and goes through the firmware setter", () => {
  for (const o of GLOBAL) {
    assert.equal(o.base, "global", o.path);
    assert.equal(o.stored, true, o.path);
    assert.equal(o.reset, false, o.path);
    assert.equal(o.apply, "setter", o.path);
    assert.equal(o.since, 20, o.path);
    assert.match(o.page, /^[A-Z. ]+$/, o.path);
    assert.ok(o.min <= o.factory && o.factory <= o.max, o.path);
  }
});

test("slots 247 to 249 of the Global object, which our patches use, are no leaf of korg.global", () => {
  assert.equal(GLOBAL.some(o => o.offset >= 247 && o.offset <= 249), false);
});

test("a program that names a Global leaf needs API 20", () => {
  assert.equal(decodeBlob(build(`korg.onEvent("ready", () => { korg.global.metronome = 3; });`)).header.apiVersion, 20);
  assert.equal(decodeBlob(build(`korg.onEvent("ready", () => { let m = korg.global.metronome; });`)).header.apiVersion, 20);
  assert.equal(decodeBlob(build(`korg.onEvent("ready", () => { ${INTENSITY} = 3; });`)).header.apiVersion, 10);
});

test("a Global leaf sets and reads in the simulator, clamps and counts a value outside the menu's limits", () => {
  const device = run(`let big = 9; let low = 0; korg.onEvent("ready", () => { korg.global.lcdContrast = low; korg.store.set(0, korg.global.lcdContrast);
    korg.global.sendFilter = big; korg.store.set(1, korg.global.sendFilter); korg.store.set(2, korg.system.repairs); });`);
  assert.deepEqual([stored(device, 0), stored(device, 1), stored(device, 2)], [18, 2, 2]);
});

test("the compiler refuses a known Global value outside the menu's limits and a misspelled Global leaf", () => {
  assert.match(refused(`korg.onEvent("ready", () => { korg.global.midiChannel = 16; });`), /0.*15.*16/);
  assert.match(refused(`korg.onEvent("ready", () => { korg.global.lcdContrast = 5; });`), /18.*42/);
  assert.match(refused(`korg.onEvent("ready", () => { korg.global.metronom = 1; });`), /korg\.global\.metronom.*metronome/);
});

// API 26: what the runtime knows about the device (base "info", plan 2026-11-10-plugin-api-1.5-complete, phase 1).
test("korg.system.device, version and limits are read only leaves of the base info and need API 26", () => {
  const info = OBJECTS.filter(o => o.base === "info");
  assert.deepEqual(info.map(o => o.path), ["korg.system.device", "korg.system.version", "korg.system.limits.ifxTypes",
    "korg.system.limits.mfxTypes", "korg.system.limits.samples"]);
  assert.deepEqual(info.map(o => o.offset), Object.values(INFO));
  for (const o of info) {
    assert.equal(o.write, false, o.path);
    assert.equal(o.stored, false, o.path);
    assert.equal(o.since, 26, o.path);
  }
  assert.equal(decodeBlob(build(`korg.onEvent("ready", () => { let d = korg.system.device; });`)).header.apiVersion, 26);
  assert.match(refused(`korg.onEvent("ready", () => { korg.system.limits.samples = 1; });`), /korg\.system\.limits\.samples/);
  assert.deepEqual(objectChildren("korg.system.limits"), ["ifxTypes", "mfxTypes", "samples"]);
});

test("the runtime knows the build of korg.system.device and the sample slots of each build", () => {
  const hooks = readFileSync(new URL("../tools/patch/script_hooks.py", import.meta.url), "utf8");
  assert.match(hooks, /BUILD_DEVICES = \{'hacktribe': 0, 'stock': 1, 'synth': 2\}/);
  assert.match(hooks, /BUILD_SAMPLES, \{0 if build == "synth" else 1000\}/);
});

test("the simulator reads the device leaves at their factory values", () => {
  const device = run(`korg.onEvent("ready", () => { korg.store.set(0, korg.system.device); korg.store.set(1, korg.system.limits.ifxTypes); korg.store.set(2, korg.system.limits.samples); });`);
  assert.deepEqual([0, 1, 2].map(i => stored(device, i)), [0, 73, 1000]);
});

// API 27: MFX 2 of the patch mfx-switch and the touch pad mode (plan 2026-11-10-plugin-api-1.5-complete, phase 2).
test("korg.touchpad.mode and the event touchpadMode need API 27", () => {
  const leaf = OBJECT_BY_PATH.get("korg.touchpad.mode");
  assert.deepEqual([leaf.base, leaf.min, leaf.max, leaf.write, leaf.since], ["touchpad", 0, 4, true, 27]);
  assert.equal(decodeBlob(build(`korg.onEvent("ready", () => { let m = korg.touchpad.mode; });`)).header.apiVersion, 27);
  assert.equal(decodeBlob(build(`korg.onEvent("touchpadMode", mode => { korg.store.set(0, mode); });`)).header.apiVersion, 27);
  assert.equal(decodeBlob(build(`korg.onEvent("ready", () => { let t = korg.pattern.current.mfx2Type; });`)).header.apiVersion, 27);
});

test("the simulator sets the touch pad mode as one key press would, with MFX 2 on, and reports it", () => {
  const device = run(`let seen = -1;
korg.onEvent("touchpadMode", mode => { seen = mode; korg.store.set(1, mode); });
korg.onEvent("ready", () => { korg.store.set(0, korg.touchpad.mode); korg.touchpad.mode = 4; korg.touchpad.mode = 0; korg.store.set(2, korg.touchpad.mode); });`);
  device.frame();
  assert.deepEqual([0, 1, 2].map(i => stored(device, i)), [2, 4, 4]);
});

test("the simulator keeps MFX 2 per pattern, 6 where a pattern has none", () => {
  const device = run(`korg.onEvent("ready", () => { korg.store.set(0, korg.pattern.current.mfx2Type); korg.pattern.current.mfx2Type = 12;
  korg.store.set(1, korg.current.mfx2Type); korg.store.set(2, korg.patterns[1].mfx2Type); korg.pattern.current.mfx2Type = 99; korg.store.set(3, korg.current.mfx2Type); });`);
  assert.deepEqual([0, 1, 2, 3].map(i => stored(device, i)), [6, 12, 6, 39]);
});

// API 28: the motion lanes and the motion switch (plan 2026-11-10-plugin-api-1.5-complete, phase 3).
test("korg.motion calls and korg.motion.enabled need API 28", () => {
  const leaf = OBJECT_BY_PATH.get("korg.motion.enabled");
  assert.deepEqual([leaf.base, leaf.min, leaf.max, leaf.write, leaf.since], ["motion", 0, 1, true, 28]);
  assert.equal(decodeBlob(build(`korg.onEvent("ready", () => { let on = korg.motion.enabled; });`)).header.apiVersion, 28);
  assert.equal(decodeBlob(build(`korg.onEvent("ready", () => { korg.motion.clearLane(korg.motion.lane(0)); });`)).header.apiVersion, 28);
  assert.equal(decodeBlob(build(`korg.onEvent("ready", () => { korg.led(0, 1); });`)).header.apiVersion < 28, true);
});

test("the simulator reads, writes and clears motion lanes as the pattern block holds them", () => {
  const device = new SimDevice();
  const block = device.hardware.patternBlock(-1);
  block[PATTERN_MOTION.owner] = 1; block[PATTERN_MOTION.owner + 1] = 2; block[PATTERN_MOTION.owner + 2] = PATTERN_MOTION.mfx;
  assert.ok(device.load(build(`korg.onEvent("ready", () => {
  korg.motion.setValue(0, 3, 64); korg.store.set(0, korg.motion.value(0, 3));
  korg.motion.setValue(1, 0, 100); korg.store.set(1, korg.motion.value(1, 0)); korg.motion.setValue(1, 0, -1); korg.store.set(2, korg.motion.value(1, 0));
  korg.motion.clearPart(0); korg.store.set(3, korg.motion.lane(0)); korg.store.set(4, korg.motion.value(0, 3));
  korg.store.set(5, korg.motion.lane(2)); korg.motion.clearMfx(); korg.store.set(6, korg.motion.lane(2)); korg.store.set(7, korg.motion.output(0));
});`)).ok);
  device.frame();
  assert.deepEqual([0, 1, 2, 3, 4, 5, 6, 7].map(i => stored(device, i)), [64, 100, -1, 0, -1, 17, 0, -1]);
});

test("the simulator switches the selected part's motion with korg.motion.enabled", () => {
  const device = run(`korg.onEvent("ready", () => { korg.store.set(0, korg.motion.enabled); korg.motion.enabled = 1; korg.store.set(1, korg.motion.enabled);
  korg.motion.enabled = 0; korg.store.set(2, korg.motion.enabled); });`);
  device.frame();
  assert.deepEqual([0, 1, 2].map(i => stored(device, i)), [0, 1, 0]);
});

// API 29: firmware states, the write event and the pattern name (plan 2026-11-10-plugin-api-1.5-complete, phase 4).
test("korg.pads.mode, korg.pads.bar, korg.screen and the events padMode, screen and write need API 29", () => {
  for (const path of ["korg.pads.mode", "korg.pads.bar", "korg.screen"]) {
    const leaf = OBJECT_BY_PATH.get(path);
    assert.deepEqual([leaf.base, leaf.write, leaf.stored, leaf.since], ["state", false, false, 29], path);
    assert.match(refused(`korg.onEvent("ready", () => { ${path} = 1; });`), new RegExp(path.replace(/\./g, "\\.")));
  }
  for (const source of [`korg.onEvent("ready", () => { let m = korg.pads.mode + korg.pads.bar + korg.screen; });`,
    `korg.onEvent("padMode", mode => { korg.store.set(0, mode); });`, `korg.onEvent("screen", number => { korg.store.set(0, number); });`,
    `korg.onEvent("write", pattern => { korg.store.set(0, pattern); });`, `let a = [0, 0]; korg.onEvent("ready", () => { korg.display.chars(a, 0, 0, 2); });`,
    `let a = [0]; korg.onEvent("ready", () => { korg.read.patternName(a, -1); });`]) {
    assert.equal(decodeBlob(build(source)).header.apiVersion, 29, source);
  }
});

test("the simulator reads the pattern name and the firmware states at their factory values", () => {
  const device = new SimDevice();
  const block = device.hardware.patternBlock(-1);
  block.set([...Buffer.from("Hi there")], 16);
  assert.ok(device.load(build(`let n = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0];
korg.onEvent("ready", () => { korg.store.set(0, korg.read.patternName(n, -1)); korg.store.set(1, n[0]); korg.store.set(2, n[7]);
  korg.store.set(3, korg.pads.mode); korg.store.set(4, korg.screen); });`)).ok);
  device.frame();
  assert.deepEqual([0, 1, 2, 3, 4].map(i => stored(device, i)), [16, 72, 101, 3, 1]);
});


// API 33: samples and saving the pattern (plan 2026-11-10-plugin-api-1.5-complete, phase 8).
test("korg.read.sampleName, korg.read.sampleInfo and korg.pattern.write need API 33 and work in the simulator", () => {
  for (const source of [`let a = [0]; korg.onEvent("ready", () => { korg.read.sampleName(a, 0); });`,
    `korg.onEvent("ready", () => { let v = korg.read.sampleInfo(0, 7); });`, `korg.onEvent("ready", () => { korg.pattern.write(); });`, `korg.onEvent("ready", () => { korg.part.copy(0, 1, 2); });`]) {
    assert.equal(decodeBlob(build(source)).header.apiVersion, 33, source);
  }
  const device = new SimDevice();
  device.hardware.samples.set(652, { name: "Kick 909", tune: -12, rate: 48000, stereo: 1 });
  device.hardware.patternBlock(-1).set([...Buffer.from("Saved")], 16);
  assert.ok(device.load(build(`let n = [0, 0, 0, 0];
korg.onEvent("ready", () => { korg.store.set(0, korg.read.sampleName(n, 652)); korg.store.set(1, n[3]);
  korg.store.set(2, korg.read.sampleInfo(652, 3)); korg.store.set(3, korg.read.sampleInfo(652, 7)); korg.store.set(4, korg.read.sampleInfo(1, 4));
  korg.store.set(5, korg.read.sampleName(n, 1)); korg.store.set(6, korg.pattern.write()); });`)).ok);
  device.frame();
  assert.deepEqual([0, 1, 2, 3, 4, 5, 6].map(i => stored(device, i)), [4, 107, -12, 48000, 0, 0, 1]);
  assert.equal(Buffer.from(device.hardware.patternBlock(device.hardware.pattern).subarray(16, 21)).toString(), "Saved");
});

test("korg.part.copy copies a part of the bank, or of the pattern in RAM for the chosen one, onto a part of the pattern in RAM", () => {
  const device = new SimDevice();
  const at = part => PATTERN_PARTS.base + part * PATTERN_PARTS.stride;
  device.hardware.patternBlock(5)[at(3) + 8] = 77;
  device.hardware.patternBlock(-1)[at(4) + 8] = 66;
  assert.ok(device.load(build(`korg.onEvent("ready", () => { korg.part.copy(5, 3, 0); korg.part.copy(${device.hardware.pattern}, 4, 1); });`)).ok);
  device.frame();
  const ram = device.hardware.patternBlock(-1);
  assert.deepEqual([ram[at(0) + 8], ram[at(1) + 8], device.hardware.patternBlock(5)[at(3) + 8]], [77, 66, 77]);
});

// API 34: power source, battery level and the firmware's LEDs (plan 2026-11-10-plugin-api-1.5-complete, phase 9).
test("korg.system.power, korg.system.battery and korg.read.led need API 34 and read the simulator's state", () => {
  for (const source of [`korg.onEvent("ready", () => { let v = korg.system.power; });`, `korg.onEvent("ready", () => { let v = korg.system.battery; });`,
    `korg.onEvent("ready", () => { let v = korg.read.led(3); });`]) {
    assert.equal(decodeBlob(build(source)).header.apiVersion, 34, source);
  }
  const device = new SimDevice();
  device.hardware.firmwareLeds[5] = 200;
  assert.ok(device.load(build(`korg.onEvent("ready", () => { korg.store.set(0, korg.system.power); korg.store.set(1, korg.system.battery);
  korg.store.set(2, korg.read.led(5)); korg.led(6, 255); korg.store.set(3, korg.read.led(6)); });`)).ok);
  device.frame();
  assert.deepEqual([0, 1, 2, 3].map(i => stored(device, i)), [1, 4, 200, 0]);
});

// API 36: the page KNOB LEDS as a leaf of base "pad", offset 4 (tools/patch/script_objects.s objects_pad_get, objects_pad_knob).
test("korg.menu.blech.customizations.led.knobLeds needs API 36, starts on, reads 0 or 1 and clamps", () => {
  const KNOB = "korg.menu.blech.customizations.led.knobLeds";
  const leaf = OBJECT_BY_PATH.get(KNOB);
  assert.deepEqual([leaf.id, leaf.base, leaf.offset, leaf.min, leaf.max, leaf.factory, leaf.write, leaf.stored, leaf.since],
    [60, "pad", 4, 0, 1, 1, true, false, 36]);
  assert.equal(decodeBlob(build(`korg.onEvent("ready", () => { let v = ${KNOB}; });`)).header.apiVersion, 36);
  const device = run(`let v = 5; korg.onEvent("ready", () => { korg.store.set(0, ${KNOB}); ${KNOB} = 0; korg.store.set(1, ${KNOB});
  ${KNOB} = v; korg.store.set(2, ${KNOB}); korg.store.set(3, korg.system.repairs); });`);
  assert.deepEqual([0, 1, 2, 3].map(i => stored(device, i)), [1, 0, 1, 1]);
});

// API 37: power save and IDLE POWER SAVE read only (base "state"), the four switches of byte 7 of the settings (base "flags2",
// tools/patch/script_objects.s objects_flags2_get and objects_flags2_set) and the event idle.
const FLAGS2 = {
  "korg.menu.blech.customizations.display.loadMeter": ["FLAGS2_LOAD_METER", false, 0],
  "korg.menu.blech.features.glideChain": ["FLAGS2_GLIDE_CHAIN", false, 0],
  "korg.menu.blech.features.glideSwitch": ["FLAGS2_GLIDE_SWITCH", false, 0],
};

test("korg.system.powerSave and korg.system.idle need API 37, are read only and read the simulator's 0", () => {
  const leaves = ["korg.system.powerSave", "korg.system.idle"].map(path => OBJECT_BY_PATH.get(path));
  assert.deepEqual(leaves.map(o => [o.id, o.base, o.offset, o.min, o.max, o.factory, o.write, o.since]),
    [[61, "state", STATE_WORDS.powerSave, 0, 1, 0, false, 37], [62, "state", STATE_WORDS.idle, 0, 4, 0, false, 37]]);
  assert.deepEqual([STATE_WORDS.powerSave, STATE_WORDS.idle], [5, 6]);
  for (const o of leaves) {
    assert.equal(decodeBlob(build(`korg.onEvent("ready", () => { let v = ${o.path}; });`)).header.apiVersion, 37, o.path);
    assert.match(refused(`korg.onEvent("ready", () => { ${o.path} = 1; });`), new RegExp(o.path.replace(/\./g, "\\.")));
  }
  const device = run(`korg.onEvent("ready", () => { korg.store.set(0, korg.system.powerSave); korg.store.set(1, korg.system.idle); });`);
  assert.deepEqual([0, 1].map(i => stored(device, i)), [0, 0]);
});

test("the switches of byte 7 are leaves of the base flags2 with the menu's masks", () => {
  for (const [path, [mask, invert, factory]] of Object.entries(FLAGS2)) {
    const o = OBJECT_BY_PATH.get(path);
    assert.deepEqual([o.base, o.offset, o.min, o.max, o.factory, o.write, o.stored, o.since],
      ["flags2", signed(mask) + (invert ? FLAGS2_INVERT : 0), 0, 1, factory, true, false, 37], path);
    assert.equal(decodeBlob(build(`korg.onEvent("ready", () => { let v = ${path}; });`)).header.apiVersion, 37, path);
  }
  assert.deepEqual(Object.keys(FLAGS2).map(path => OBJECT_BY_PATH.get(path).id), [63, 65, 66]);
  // BATTERY % has no leaf yet; TUBE is the base tube (API 41), IDLE SAVE the byte M_IDLE (their own tests)
  const known = signed("FLAGS2_KNOWN") & ~signed("FLAGS2_BATT_OFF") & ~signed("FLAGS2_TUBE") & ~signed("FLAGS2_IDLE_OFF");
  assert.equal(Object.values(FLAGS2).reduce((all, [mask]) => all | signed(mask), 0), known, "one leaf per known bit");
});

test("IDLE SAVE is the menu byte M_IDLE with OFF, ON and BATTERY ONLY, BATTERY ONLY without a settings file", () => {
  const o = OBJECT_BY_PATH.get("korg.menu.blech.customizations.powerSave.idleSave");
  assert.deepEqual([o.id, o.base, o.offset, o.type, o.min, o.max, o.factory, o.write, o.stored, o.since],
    [64, "menu", signed("M_IDLE"), "u8", 0, 2, 2, true, false, 37]);
  assert.deepEqual(["IDLE_OFF", "IDLE_ON", "IDLE_BATT"].map(signed), [0, 1, 2]);
  assert.equal(o.apply, "keepAwake", "a write starts the time again like the dial");
  assert.equal(decodeBlob(build(`korg.onEvent("ready", () => { let v = ${o.path}; });`)).header.apiVersion, 37);
});

test("a plugin switches the three bits and IDLE SAVE and the simulated device keeps them inside the range", () => {
  const [lm, chain, sw] = Object.keys(FLAGS2);
  const idle = "korg.menu.blech.customizations.powerSave.idleSave";
  const device = run(`let v = 7; korg.onEvent("ready", () => { korg.store.set(0, ${lm}); korg.store.set(1, ${idle});
  ${lm} = 1; ${idle} = 0; ${chain} = v; ${sw} = 1;
  korg.store.set(2, ${lm}); korg.store.set(3, ${idle}); korg.store.set(4, ${chain}); korg.store.set(5, ${sw}); korg.store.set(6, korg.system.repairs); });`);
  assert.deepEqual([0, 1, 2, 3, 4, 5, 6].map(i => stored(device, i)), [0, 2, 1, 0, 1, 1, 1]);
});

test("the event idle carries the stage and needs API 37", () => {
  assert.equal(decodeBlob(build(`korg.onEvent("idle", (stage) => { korg.store.set(0, stage); });`)).header.apiVersion, 37);
  const events = readFileSync(new URL("../tools/patch/script_events.s", import.meta.url), "utf8");
  assert.match(events, /mov r0, #6\n    ldr r1, =objects_idle_last\n    mov r2, #EV_IDLE\n    bl events_state/);
});

// API 41: the pages TUBE, TUBE DRIVE and TUBE ASYM of the patch tube-curve (base "tube", script_objects.s objects_tube_get and
// objects_tube_set).
const TUBE_LEAVES = ["korg.menu.blech.features.tube", "korg.menu.blech.features.tubeDrive", "korg.menu.blech.features.tubeAsym"];

test("TUBE, TUBE DRIVE and TUBE ASYM are leaves of base tube with the pages' ranges and need API 41", () => {
  assert.deepEqual(TUBE_LEAVES.map(path => { const o = OBJECT_BY_PATH.get(path); return [o.id, o.base, o.offset, o.min, o.max, o.factory, o.write, o.stored, o.since]; }),
    [[67, "tube", 0, 0, 1, 0, true, false, 41], [68, "tube", 1, 1, 7, 5, true, false, 41], [69, "tube", 2, 0, 7, 4, true, false, 41]]);
  assert.deepEqual(["TUBE_DEFAULT", "TUBE_ASYM_DEFAULT"].map(signed), [5, 4], "the factory values are the menu's");
  for (const path of TUBE_LEAVES) assert.equal(decodeBlob(build(`korg.onEvent("ready", () => { let v = ${path}; });`)).header.apiVersion, 41, path);
});

test("a plugin sets the three tube pages and the simulated device keeps them inside the range", () => {
  const [tube, drive, asym] = TUBE_LEAVES;
  const device = run(`let v = 9; korg.onEvent("ready", () => { korg.store.set(0, ${tube}); korg.store.set(1, ${drive}); korg.store.set(2, ${asym});
  ${tube} = 1; ${drive} = v; ${asym} = 0;
  korg.store.set(3, ${tube}); korg.store.set(4, ${drive}); korg.store.set(5, ${asym}); korg.store.set(6, korg.system.repairs); });`);
  assert.deepEqual([0, 1, 2, 3, 4, 5, 6].map(i => stored(device, i)), [0, 5, 4, 1, 7, 0, 1]);
});

test("korg.record.running, seconds and gaps need API 42, are read only and read the simulator's 0", () => {
  const leaves = ["korg.record.running", "korg.record.seconds", "korg.record.gaps"].map(path => OBJECT_BY_PATH.get(path));
  assert.deepEqual(leaves.map(o => [o.id, o.base, o.offset, o.factory, o.write, o.since]),
    [[70, "state", 7, 0, false, 42], [71, "state", 8, 0, false, 42], [72, "state", 9, 0, false, 42]]);
  for (const o of leaves) {
    assert.equal(decodeBlob(build(`korg.onEvent("ready", () => { let v = ${o.path}; });`)).header.apiVersion, 42, o.path);
    assert.match(refused(`korg.onEvent("ready", () => { ${o.path} = 1; });`), new RegExp(o.path.replace(/\./g, "\\.")));
  }
  const device = run(`korg.onEvent("ready", () => { korg.store.set(0, korg.record.running); korg.store.set(1, korg.record.seconds); korg.store.set(2, korg.record.gaps); });`);
  assert.deepEqual([0, 1, 2].map(i => stored(device, i)), [0, 0, 0]);
});
