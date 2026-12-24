import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { setUp, sdMenu, pickModel, connectReal, disconnectReal } from "./harness.mjs";
import { tempDir } from "../support/lifetime.mjs";
import { fakeService, fakeEsxService, TOKEN, ESX_TOKEN } from "./support/fake-emu.mjs";
import { makeEsxPart, makeFirmware, makeZip } from "../helpers.mjs";
import { KORG_DOWNLOADS } from "../../src/patcher.mjs";
import { severeViolations } from "./support/axe.mjs";

// The ESX-1 in the emulator page, against stand-ins of both services (fake-emu.mjs): the link with its esx part, the
// three files, the character display with its symbols, the controls, the LEDs and the power key. The folders the
// services would use are throwaway ones: nothing here may touch ~/.gelumpe.
const SD_DIR = tempDir("cee-e2e-sd-");
const SM_DIR = tempDir("cee-e2e-sm-");
process.env.GELUMPE_SD_DIR = SD_DIR;
process.env.GELUMPE_SM_DIR = SM_DIR;
process.env.GELUMPE_NAND_DIR = tempDir("cee-e2e-nand-");
let h;
let e2;
let esx;
// What the page server names in /emu.json once the stand-ins listen: both services, as `npm start` runs them.
const served = {};

before(async () => {
  h = await setUp(() => [], { emu: served });
  e2 = await fakeService(new URL(h.url).origin, { sdDir: SD_DIR });
  esx = await fakeEsxService(new URL(h.url).origin, { smDir: SM_DIR });
  Object.assign(served, { port: e2.port, token: TOKEN, esx: { port: esx.port, token: ESX_TOKEN } });
});
after(async () => {
  for (const fake of [e2, esx]) { fake.server.closeAllConnections?.(); fake.server.close(); }
  await h.tearDown();
});

// Made-up files with the heads of the ESX-1's three (test/helpers.mjs), of different sizes so their order shows.
const FILES = { BFS: makeEsxPart("BFS", { size: 512 }), BSS: makeEsxPart("BSS", { size: 1024 }), BDS: makeEsxPart("BDS", { size: 768 }) };
const link = () => `${h.url}#emu=${e2.port}:${TOKEN}&esx=${esx.port}:${ESX_TOKEN}`;
const settle = ms => new Promise(r => setTimeout(r, ms));

/** The page linked to both stand-ins, with the ESX-1's files chosen in the order `order`. */
async function esxPage(order = ["BDS", "BFS", "BSS"]) {
  for (const context of h.browser.contexts()) await context.close();
  esx.reset();
  const page = await h.page();
  await page.goto(link());
  await page.setInputFiles("#cee-emu-vsb", order.map(kind => h.file(`ESX0102.${kind}`, FILES[kind])));
  await page.locator("#cee-emu-vsb ~ .ui-dropzone-files", { hasText: "Firmware der ESX-1" }).waitFor();
  return page;
}

async function runningPage() {
  const page = await esxPage();
  await page.click("#cee-esx-power");
  await page.waitForFunction(() => document.querySelector("#cee-esx").dataset.power === "on");
  esx.seen.inputs.length = 0;
  return page;
}

/** RGB of one canvas pixel of the ESX-1's display. */
const pixel = (page, x, y) => page.evaluate(([px, py]) => {
  const c = document.querySelector("#cee-esx-lcd");
  return Array.from(c.getContext("2d").getImageData(px, py, 1, 1).data.slice(0, 3));
}, [x, y]);
/** The middle of dot (x, y) of character `cell` in `line`: a character is 6 dots apart across, 9 down, 8 pixels a dot. */
const dot = (line, cell, x, y) => [(cell * 6 + x) * 8 + 3, (line * 9 + y) * 8 + 3];

test("esx: the three files go to the ESX-1's service as BFS, BSS, BDS, the front and its display come up", async () => {
  const page = await esxPage();
  assert.equal(new URL(page.url()).hash.includes(ESX_TOKEN), false, "the key leaves the address bar");
  assert.equal(await page.locator("#cee-esx").isVisible(), true, "the ESX-1's front");
  assert.equal(await page.locator("#cee-e2").isVisible(), false, "the Electribe 2's front is away");
  assert.equal(await page.isChecked("#cee-emu-model-esx input"), true, "the switch follows the files");
  assert.equal(await page.locator("#cee-emu-offer").isVisible(), true, "the switched-off display offers the firmware");
  assert.match(await page.locator("#cee-emu-offer").textContent(), /ESX-1/);
  assert.equal(await page.getAttribute("#cee-esx-power", "aria-pressed"), "false", "the switch stands out");
  assert.equal(await page.getAttribute("#cee-esx-left", "aria-label"), "Pfeil nach links");
  assert.equal(await page.getAttribute("#cee-esx-right", "aria-label"), "Pfeil nach rechts");
  const before = e2.seen.firmware;
  await page.click("#cee-esx-power");
  await page.waitForFunction(() => document.querySelector("#cee-esx").dataset.power === "on");
  assert.equal(await page.getAttribute("#cee-esx-power", "aria-pressed"), "true", "it stays pressed in while the ESX-1 is on");
  assert.deepEqual([...esx.seen.firmwareBody], [...FILES.BFS, ...FILES.BSS, ...FILES.BDS], "in the order BFS, BSS, BDS, whatever the order chosen");
  assert.deepEqual(esx.seen.start.held, []);
  const stands = Object.fromEntries(esx.seen.start.controls.map(c => [c.kind === "knob" ? c.index : c.kind, c.value]));
  assert.deepEqual(stands, { 0: 1023, 1: 1023, 2: 514, 3: 1023, 4: 512, 5: 1023, 7: 512, 8: 512, 9: 1023, 10: 0, 11: 0, 12: 1023, 13: 0, effect: 11 },
    "the knobs and the Effect switch stand from the start as drawn");
  assert.equal(e2.seen.firmware, before, "nothing went to the Electribe 2's service");

  // Line 1: "ESX TES" and the own character 2, a full block, in its last cell; cell 3 is a space.
  await page.waitForFunction(() => document.querySelector("#cee-esx-where").textContent === "ESX TES / A.01");
  const lit = await pixel(page, ...dot(0, 7, 2, 4));
  const blank = await pixel(page, ...dot(0, 3, 2, 4));
  assert.notDeepEqual(lit, blank, "an own character from the CGRAM bytes is drawn");
  assert.deepEqual(await pixel(page, ...dot(0, 0, 0, 0)), lit, "E from the page's font: its top left dot is set");
  assert.deepEqual(await pixel(page, ...dot(1, 0, 0, 0)), blank, "A: its top left dot is clear");
  // The symbols are the dots of the two hidden cells after line 2 (data/panel-esx.mjs).
  assert.equal(await page.getAttribute("#cee-esx-sym-pattern", "data-lit"), "on");
  assert.equal(await page.getAttribute("#cee-esx-sym-song", "data-lit"), "off");
  assert.equal(await page.getAttribute("#cee-esx-sym-play", "data-lit"), "on");
  assert.equal(await page.getAttribute("#cee-esx-bar-drum1", "data-lit"), "on");
  assert.equal(await page.getAttribute("#cee-esx-bar-drum2", "data-lit"), "off");
  assert.deepEqual(page.errors, []);
});

test("esx: keys, a knob, the dial, the Effect switch and the ribbon send what the ESX-1's service takes", async () => {
  const page = await runningPage();
  await page.click("#cee-esx-pattern");
  await page.locator("#cee-esx-cutoff").focus();
  await page.keyboard.press("Home");
  await page.locator("#cee-esx-depth").focus();
  await page.keyboard.press("Home");
  await page.locator("#cee-esx-dial").focus();
  await page.keyboard.press("ArrowUp");
  await page.locator("#cee-esx-effect").focus();
  await page.keyboard.press("ArrowRight");
  assert.equal(await page.getAttribute("#cee-esx-effect", "aria-valuetext"), "DECIMATOR", "clockwise after DISTORTION");
  const ribbon = await page.locator("#cee-esx-ribbon").boundingBox();
  await page.mouse.move(ribbon.x + ribbon.width / 2, ribbon.y + ribbon.height - 1);
  await page.mouse.down();
  await page.mouse.up();
  const until = Date.now() + 5000;
  while (esx.seen.inputs.length < 8 && Date.now() < until) await settle(50);
  const touched = esx.seen.inputs[6];
  assert.ok(touched?.index === 6 && touched.value < 40, `the ribbon touched at its bottom, got ${JSON.stringify(touched)}`);
  assert.deepEqual(esx.seen.inputs, [
    { kind: "button", row: 9, column: 5, down: true }, { kind: "button", row: 9, column: 5, down: false },
    { kind: "knob", index: 3, value: 0 },
    { kind: "knob", index: 1, value: 0 },
    { kind: "encoder", index: 0, delta: 1 },
    { kind: "effect", value: 12 },
    touched,
    { kind: "knob", index: 6, value: 1023 },
  ]);
  assert.equal(e2.seen.inputs.length, 0, "nothing went to the Electribe 2's service");
  assert.deepEqual(page.errors, []);
});

test("esx: PITCH, PAN, EG INT and DEPTH go from -63 to 63 in the panel beside the knob, and keep their place while it is off", async () => {
  const page = await runningPage();
  for (const [id, value] of [["pitch", "0"], ["pan", "0"], ["egInt", "0"], ["depth", "63"]]) {
    await page.locator(`#cee-esx-${id}`).focus();
    await page.keyboard.press("Enter");
    const [number, range] = ["number", "range"].map(kind => page.locator(`#cee-esx-pop-${kind}`));
    for (const input of [number, range]) {
      assert.deepEqual([await input.inputValue(), await input.getAttribute("min"), await input.getAttribute("max")], [value, "-63", "63"], id);
    }
    await page.keyboard.press("Escape");
  }
  await page.locator("#cee-esx-egInt").focus();
  await page.keyboard.press("Enter");
  await page.fill("#cee-esx-pop-number", "-20");
  assert.equal(await page.getAttribute("#cee-esx-egInt", "aria-valuenow"), "-20");
  await page.keyboard.press("Escape");
  await page.locator("#cee-esx-cutoff").focus();
  await page.keyboard.press("Enter");
  assert.deepEqual([await page.inputValue("#cee-esx-pop-number"), await page.getAttribute("#cee-esx-pop-number", "min")], ["127", "0"]);
  await page.keyboard.press("Escape");
  const until = Date.now() + 5000;
  while (!esx.seen.inputs.length && Date.now() < until) await settle(50);
  assert.deepEqual(esx.seen.inputs, [{ kind: "knob", index: 7, value: 305 }]);
  assert.deepEqual(page.errors, []);
});

test("esx: PITCH/GLIDE goes from 0 to 127 while a keyboard part is selected, and the knob stays where it is", async () => {
  const page = await runningPage();
  const pitch = page.locator("#cee-esx-pitch");
  const scale = () => pitch.evaluate(node => ["now", "min", "max"].map(name => node.getAttribute(`aria-value${name}`)));
  const LEDS = { drum1: 40, drum2: 41, keyboard1: 80 };
  const light = async (...parts) => {
    esx.broadcast("leds", Object.fromEntries(parts.map(id => [LEDS[id], 255])));
    await page.waitForFunction(([all, on]) => all.every(id =>
      (document.querySelector(`#cee-esx-${id}`).dataset.lit === "on") === on.includes(id)), [Object.keys(LEDS), parts]);
  };
  await light("keyboard1");
  assert.deepEqual(await scale(), ["64", "0", "127"]);
  await light("drum1", "drum2", "keyboard1");
  assert.deepEqual(await scale(), ["64", "0", "127"], "PART MUTE lights more than the selected part");
  esx.seen.inputs.length = 0;
  await pitch.focus();
  await page.keyboard.press("End");
  await light("drum1");
  assert.deepEqual(await scale(), ["63", "-63", "63"]);
  const until = Date.now() + 5000;
  while (!esx.seen.inputs.length && Date.now() < until) await settle(50);
  assert.deepEqual(esx.seen.inputs, [{ kind: "knob", index: 4, value: 1023 }], "the other scale sends nothing");
  assert.deepEqual(page.errors, []);
});

test("esx: the LEDs show what the service lights, in the keys and beside them, and the power key switches it off", async () => {
  const page = await runningPage();
  await page.waitForFunction(() => document.querySelector("#cee-esx-pattern").dataset.lit === "on");
  assert.equal(await page.getAttribute("#cee-esx-patternSet", "data-lit"), "on");
  assert.equal(await page.getAttribute("#cee-esx-green1", "data-lit"), "on", "the first LED of the green row");
  assert.equal(await page.getAttribute("#cee-esx-red1", "data-lit"), "off");
  assert.equal(await page.getAttribute("#cee-esx-play", "data-lit"), "off");
  assert.match(await page.getAttribute("#cee-esx-pattern", "aria-label"), /PATTERN/);

  esx.broadcast("leds", { 43: 255 });                  // PLAY's first LED (5,3)
  await page.waitForFunction(() => document.querySelector("#cee-esx-play").dataset.lit === "on");
  assert.equal(await page.getAttribute("#cee-esx-pattern", "data-lit"), "off", "an LED not in the event is dark");

  await page.click("#cee-esx-power");
  await page.waitForFunction(() => document.querySelector("#cee-esx").dataset.power === "off");
  assert.deepEqual(esx.seen.inputs.filter(i => i.kind === "power")[0], { kind: "power", down: true }, "a press switches it off");
  assert.equal(await page.locator("#cee-esx-lcd").evaluate(n => getComputedStyle(n).visibility), "hidden", "no display while off");
  assert.equal(await page.getAttribute("#cee-esx-play", "data-lit"), "off", "the LEDs go dark");
  assert.equal(await page.locator("#cee-emu-offer").isVisible(), true);
  assert.deepEqual(page.errors, []);
});

test("esx: the switch in the settings menu shows the Electribe 2 first and the ESX-1 before its files, which its power key asks for", async () => {
  for (const context of h.browser.contexts()) await context.close();
  esx.reset();
  const page = await h.page();
  await page.goto(link());
  await page.locator("#cee-e2").waitFor();
  assert.equal(await page.isChecked("#cee-emu-model-e2 input"), true, "the Electribe 2 first");
  assert.equal(await page.getAttribute("#cee-emu-model", "aria-label"), "Emuliertes Gerät");
  assert.equal(await page.locator("#cee-esx").isVisible(), false);

  await pickModel(page, "esx");
  await page.locator("#cee-esx").waitFor();
  assert.equal(await page.locator("#cee-e2").isVisible(), false, "the Electribe 2's front is away");
  assert.equal(await page.locator("#cee-esx #cee-emu-offer strong").textContent(), ".BFS .BSS .BDS", "its display asks for the three files");
  for (const id of ["fx", "mod"]) await page.waitForFunction(tab => document.querySelector(`#cee-tab-${tab}`).getAttribute("aria-disabled") === "true", id);
  const firmware = esx.seen.firmware;
  await page.click("#cee-esx-power");
  await page.waitForFunction(() => document.querySelector("#cee-esx").dataset.power === "on");
  // "NO" centred on line 1: N in cell 3, whose left column is set; cell 0 is a space
  assert.notDeepEqual(await pixel(page, ...dot(0, 3, 0, 0)), await pixel(page, ...dot(0, 0, 0, 0)), "NO FILES on its display");
  assert.equal(esx.seen.firmware, firmware, "nothing went to the service");
  assert.match(await page.locator("#cee-emu-firmware").textContent(), /Firmware fehlt.*Firmware der ESX-1/s);
  await page.keyboard.press("Escape");
  await page.locator("#cee-emu-firmware").waitFor({ state: "hidden" });

  // Back to the Electribe 2: the ESX-1's display goes off with it, and the switch is the one way back as well.
  await pickModel(page, "e2");
  await page.locator("#cee-e2").waitFor();
  assert.equal(await page.getAttribute("#cee-esx", "data-power"), "off");
  assert.equal(await page.locator("#cee-e2 #cee-emu-offer strong").textContent(), "SYSTEM.VSB");
  assert.deepEqual(page.errors, []);
});

test("esx: a reload shows the ESX-1 again without its files, and the emulator's own window follows the choice", async () => {
  for (const context of h.browser.contexts()) await context.close();
  esx.reset();
  const page = await h.page();
  await page.goto(link());
  await page.locator("#cee-e2").waitFor();
  await pickModel(page, "esx");
  await page.locator("#cee-esx").waitFor();
  await page.reload();
  await page.locator("#cee-esx").waitFor();
  await pickModel(page, "e2");

  await sdMenu(page);
  const [win] = await Promise.all([page.context().waitForEvent("page"), page.click("#cee-emu-pop")]);
  await win.locator("#cee-e2").waitFor();
  assert.equal(await win.locator("#cee-emu-model").count(), 0, "the window shows the device only");
  await pickModel(page, "esx");
  await win.locator("#cee-esx").waitFor();
  assert.deepEqual(page.errors, []);
});

test("esx: a file missing or damaged is named and nothing is sent; with the ESX-1 the editor's pages stay shut", async () => {
  for (const context of h.browser.contexts()) await context.close();
  esx.reset();
  const page = await h.page();
  await page.goto(link());
  const firmware = esx.seen.firmware;
  await page.setInputFiles("#cee-emu-vsb", [h.file("A.BFS", FILES.BFS), h.file("A.BSS", FILES.BSS)]);
  await page.locator("#cee-emu-vsb ~ .ui-dropzone-files", { hasText: "fehlt .BDS" }).waitFor();
  await page.locator("#app-toasts .cee-toast", { hasText: "fehlt .BDS" }).waitFor();
  const damaged = Uint8Array.from(FILES.BDS);
  damaged[100] ^= 1;
  await page.setInputFiles("#cee-emu-vsb", [h.file("A.BFS", FILES.BFS), h.file("A.BSS", FILES.BSS), h.file("B.BDS", damaged)]);
  await page.locator("#cee-emu-vsb ~ .ui-dropzone-files", { hasText: "beschädigt" }).waitFor();
  assert.equal(await page.locator("#cee-esx").isVisible(), false, "the front stays the Electribe 2's");
  assert.equal(esx.seen.firmware, firmware, "nothing went to the service");

  await page.setInputFiles("#cee-emu-vsb", [h.file("A.BSS", FILES.BSS), h.file("A.BFS", FILES.BFS), h.file("A.BDS", FILES.BDS)]);
  await page.locator("#cee-esx").waitFor();
  for (const id of ["fx", "mod"]) {
    await page.waitForFunction(tab => document.querySelector(`#cee-tab-${tab}`).getAttribute("aria-disabled") === "true", id);
    assert.equal(await page.getAttribute(`#cee-tab-${id}`, "title"), "Nicht mit der ESX-1", id);
  }
  assert.deepEqual(page.errors, []);
});

test("esx: the card in the SD card menu is the ESX-1's SmartMedia card, and a VSB brings the Electribe 2 back", async () => {
  const page = await esxPage();
  await sdMenu(page);
  await page.locator("#cee-sd-open", { hasText: "SmartMedia-Karte öffnen" }).waitFor();
  await page.waitForFunction(() => !document.querySelector("#cee-sd-inserted").disabled);
  const calls = e2.seen.sdCalls.length;
  await page.locator("label.ui-switch", { hasText: "Karte eingelegt" }).click();
  await page.waitForFunction(() => document.querySelector("#cee-sd-inserted").checked && !document.querySelector("#cee-sd-inserted").disabled);
  assert.deepEqual(esx.seen.sdCalls.slice(-1), ["/sd/insert"], "the card went into the ESX-1's slot");
  assert.equal(e2.seen.sdCalls.length, calls, "not into the Electribe 2's");

  await page.setInputFiles("#cee-emu-vsb", h.file("system.vsb", new Uint8Array(0x200100)));
  await page.locator("#cee-e2").waitFor();
  assert.equal(await page.locator("#cee-esx").isVisible(), false);
  assert.equal(await page.isChecked("#cee-emu-model-e2 input"), true, "the switch follows the VSB");
  await page.locator("#cee-sd-open", { hasText: "SD-Karte öffnen" }).waitFor({ state: "attached" });
  assert.deepEqual(page.errors, []);
});

test("esx: after a reload the ESX-1 comes back with its files, from this browser", async () => {
  const page = await esxPage();
  // What this browser keeps is written a moment after the files are taken: reloaded before that, it holds nothing yet.
  await page.waitForFunction(() => new Promise(resolve => {
    const open = indexedDB.open("cee.emu.files", 1);
    open.onerror = () => resolve(false);
    open.onsuccess = () => {
      const get = open.result.transaction("files").objectStore("files").get("model");
      get.onsuccess = () => { open.result.close(); resolve(get.result === "esx"); };
      get.onerror = () => { open.result.close(); resolve(false); };
    };
  }));
  await page.reload();
  await page.locator("#cee-esx").waitFor();
  await page.locator("#cee-emu-vsb ~ .ui-dropzone-files", { hasText: "vom letzten Mal" }).waitFor();
  assert.equal(await page.locator("#cee-e2").isVisible(), false);
  assert.equal(await page.isChecked("#cee-emu-model-esx input"), true);
  esx.seen.firmwareBody = null;
  await page.click("#cee-esx-power");
  await page.waitForFunction(() => document.querySelector("#cee-esx").dataset.power === "on");
  assert.deepEqual([...esx.seen.firmwareBody], [...FILES.BFS, ...FILES.BSS, ...FILES.BDS]);
  assert.deepEqual(page.errors, []);
});

/** What this browser keeps for the emulator: its keys, and the device shown last. */
const kept = page => page.evaluate(() => new Promise(resolve => {
  const open = indexedDB.open("cee.emu.files", 1);
  open.onerror = () => resolve(null);
  open.onsuccess = () => {
    const store = open.result.transaction("files").objectStore("files");
    const keys = store.getAllKeys();
    const model = store.get("model");
    model.onsuccess = () => { open.result.close(); resolve({ keys: keys.result.map(String).sort(), model: model.result }); };
  };
}));

test("esx: a link that names one service gets the other from the page server, as each service prints its own", async () => {
  for (const context of h.browser.contexts()) await context.close();
  esx.reset();
  e2.seen.firmwareBody = null;
  // The ESX-1's link only: a VSB still boots on the Electribe 2's service.
  let page = await h.page();
  await page.goto(`${h.url}#esx=${esx.port}:${ESX_TOKEN}`);
  await page.setInputFiles("#cee-emu-vsb", h.file("system.vsb", new Uint8Array(0x200100)));
  await page.locator("#cee-emu-vsb ~ .ui-dropzone-files", { hasText: "system.vsb" }).waitFor();
  await page.click("#cee-e2-power");
  await page.waitForFunction(() => document.querySelector("#cee-e2").dataset.power === "on");
  assert.equal(e2.seen.firmwareBody?.length, 0x200100, "the VSB went to the Electribe 2's service");
  assert.deepEqual(page.errors, []);
  // The Electribe 2's link only: the ESX-1's files boot on the ESX-1's service.
  page = await h.page();
  await page.goto(`${h.url}#emu=${e2.port}:${TOKEN}`);
  await page.setInputFiles("#cee-emu-vsb", ["BFS", "BSS", "BDS"].map(kind => h.file(`ESX0102.${kind}`, FILES[kind])));
  await page.locator("#cee-emu-vsb ~ .ui-dropzone-files", { hasText: "Firmware der ESX-1" }).waitFor();
  await page.click("#cee-esx-power");
  await page.waitForFunction(() => document.querySelector("#cee-esx").dataset.power === "on");
  assert.deepEqual([...esx.seen.firmwareBody], [...FILES.BFS, ...FILES.BSS, ...FILES.BDS]);
  assert.deepEqual(page.errors, []);
});

test("esx: the power key switches it off and the front stays off, though the answer to the press comes after the status", async () => {
  const page = await runningPage();
  await page.evaluate(() => {
    window.__powers = [];
    new MutationObserver(records => {
      for (const r of records) if (r.target.dataset.power !== r.oldValue) window.__powers.push(r.target.dataset.power);
    }).observe(document.querySelector("#cee-esx"), { attributes: true, attributeFilter: ["data-power"], attributeOldValue: true });
  });
  await page.click("#cee-esx-power");
  await page.waitForFunction(() => document.querySelector("#cee-esx").dataset.power === "off");
  const until = Date.now() + 5000;
  while (esx.seen.inputs.length < 2 && Date.now() < until) await settle(50);
  await settle(400);                                         // the answers to the press (100 ms late) and the release are in
  assert.deepEqual(esx.seen.inputs, [{ kind: "power", down: true }, { kind: "power", down: false }]);
  assert.deepEqual(await page.evaluate(() => window.__powers), ["off"], "never on again");
  assert.match(await page.locator("#cee-emu-status").textContent(), /Die ESX-1 ist aus\./);
  assert.equal(await page.locator("#app-toasts .cee-toast", { hasText: "läuft nicht" }).count(), 0);
  assert.equal(await page.locator("#cee-emu-offer").isVisible(), true);
  assert.deepEqual(page.errors, []);
});

test("esx: PART MUTE, SOLO and PATTERN SET latch with a short click, so a part or a step can be pressed with them", async () => {
  const page = await runningPage();
  await page.click("#cee-esx-partMute");
  assert.equal(await page.getAttribute("#cee-esx-partMute", "aria-pressed"), "true", "latched");
  await page.click("#cee-esx-drum1");
  await page.click("#cee-esx-partMute");
  await page.click("#cee-esx-patternSet");
  await page.click("#cee-esx-step1");
  await page.click("#cee-esx-patternSet");
  const until = Date.now() + 5000;
  while (esx.seen.inputs.length < 8 && Date.now() < until) await settle(50);
  const key = (row, column, down) => ({ kind: "button", row, column, down });
  assert.deepEqual(esx.seen.inputs, [
    key(10, 2, true), key(0, 3, true), key(0, 3, false), key(10, 2, false),
    key(0, 0, true), key(0, 5, true), key(0, 5, false), key(0, 0, false),
  ]);
  assert.equal(await page.getAttribute("#cee-esx-partMute", "aria-pressed"), "false");
  assert.deepEqual(page.errors, []);
});

test("esx: keys held while it is off go with the power key, and SHIFT and the latching keys stay toggles", async () => {
  const page = await esxPage();
  for (const id of ["shift", "partMute", "pattern"]) {
    await page.click(`#cee-esx-${id}`);
    assert.equal(await page.getAttribute(`#cee-esx-${id}`, "aria-pressed"), "true", `${id} held for the start`);
  }
  await page.click("#cee-esx-shift");
  await page.click("#cee-esx-pattern");
  assert.equal(await page.getAttribute("#cee-esx-shift", "aria-pressed"), "false", "let go, SHIFT is a toggle still");
  assert.equal(await page.getAttribute("#cee-esx-pattern", "aria-pressed"), null, "a key that is no toggle says nothing");
  assert.deepEqual(esx.seen.inputs, [], "nothing goes to the service while it is off");
  await page.click("#cee-esx-power");
  await page.waitForFunction(() => document.querySelector("#cee-esx").dataset.power === "on");
  assert.deepEqual(esx.seen.start.held, [[10, 2]], "PART MUTE held from power on");
  assert.equal(await page.getAttribute("#cee-esx-partMute", "data-held"), "false", "let go once it runs");
  assert.equal(await page.getAttribute("#cee-esx-partMute", "aria-pressed"), "false", "and a toggle again");
  assert.deepEqual(page.errors, []);
});

test("esx: a file that is no firmware, chosen while the ESX-1 is shown, changes nothing: both devices keep their files", async () => {
  for (const context of h.browser.contexts()) await context.close();
  esx.reset();
  const page = await h.page();
  await page.goto(link());
  assert.match(await page.getAttribute("#cee-emu-offer", "title"), /SYSTEM\.VSB der Electribe 2 oder \.BFS, \.BSS und \.BDS der ESX-1/, "the empty display names both");
  await page.setInputFiles("#cee-emu-vsb", h.file("system.vsb", new Uint8Array(0x200100)));
  await page.locator("#cee-emu-vsb ~ .ui-dropzone-files", { hasText: "system.vsb" }).waitFor();
  await page.setInputFiles("#cee-emu-vsb", ["BFS", "BSS", "BDS"].map(kind => h.file(`ESX0102.${kind}`, FILES[kind])));
  await page.locator("#cee-emu-vsb ~ .ui-dropzone-files", { hasText: "Firmware der ESX-1" }).waitFor();
  await page.waitForFunction(() => document.querySelector("#cee-emu").dataset.model === "esx");
  await page.setInputFiles("#cee-emu-vsb", h.file("wrong.txt", new TextEncoder().encode("not a firmware.")));
  await page.locator("#app-toasts .cee-toast", { hasText: "wrong.txt" }).first().waitFor();
  assert.equal(await page.locator("#cee-esx").isVisible(), true, "the ESX-1 stays shown");
  await settle(300);
  assert.deepEqual(await kept(page), { keys: ["esx", "model", "vsb"], model: "esx" }, "the VSB and the ESX-1's files stay in this browser");
  assert.deepEqual(page.errors, []);
});

test("esx: with a real Electribe 2 connected, the ESX-1's front still runs the emulator", async () => {
  for (const context of h.browser.contexts()) await context.close();
  esx.reset();
  h.file("system.vsb", await makeFirmware([]));                // what the simulated Electribe 2 holds
  const page = await h.page({ device: true });
  await page.goto(link());
  await page.evaluate(() => window.__ceeStubReady);
  await connectReal(page);
  await disconnectReal(page);
  await page.setInputFiles("#cee-emu-vsb", ["BFS", "BSS", "BDS"].map(kind => h.file(`ESX0102.${kind}`, FILES[kind])));
  await page.locator("#cee-esx").waitFor();
  await page.click("#cee-esx-power");
  await page.waitForFunction(() => document.querySelector("#cee-esx").dataset.power === "on");
  assert.deepEqual([...esx.seen.firmwareBody], [...FILES.BFS, ...FILES.BSS, ...FILES.BDS]);
  assert.equal(await page.locator("#cee-mode-switch").isChecked(), false, "the real device stays disconnected");
  assert.deepEqual(page.errors, []);
});

test("esx: the ESX-1 has no USB port, so its page offers no real device and no USB state; the Electribe 2's does", async () => {
  const page = await esxPage();
  await sdMenu(page);
  assert.equal(await page.locator("#cee-mode-switch-row").isVisible(), false);
  assert.equal(await page.locator("#cee-usb").isVisible(), false);
  await page.click("#cee-emu-model-e2");
  assert.equal(await page.locator("#cee-mode-switch-row").isVisible(), true);
  assert.equal(await page.locator("#cee-usb").isVisible(), true);
  await page.click("#cee-emu-model-esx");
  assert.equal(await page.evaluate(() => document.activeElement.value), "esx", "the focus stays on the choice");
  await page.keyboard.press("Escape");
  await page.click("#cee-tab-patcher");
  assert.equal(await page.locator("#cee-usb").isVisible(), true, "other pages keep the USB state");
  assert.deepEqual(page.errors, []);
});

test("esx: without the ESX-1's service the card says how to start it", async () => {
  for (const context of h.browser.contexts()) await context.close();
  esx.reset();
  const named = { ...served };
  for (const key of Object.keys(served)) delete served[key];       // a page server that names no service
  try {
    const page = await h.page();
    await page.goto(`${h.url}#emu=${e2.port}:${TOKEN}`);
    await page.waitForTimeout(1000);   // past the reading of the Electribe 2's card, which would say it as well
    await page.setInputFiles("#cee-emu-vsb", ["BFS", "BSS", "BDS"].map(kind => h.file(`ESX0102.${kind}`, FILES[kind])));
    await page.locator("#cee-esx").waitFor();
    await page.locator("#app-toasts .cee-toast", { hasText: "npm run emu:esx" }).first().waitFor();
    assert.deepEqual(page.errors, []);
  } finally {
    Object.assign(served, named);
  }
});

test("esx: on a phone and on a computer every control of the front can be hit, none lies over another", async () => {
  const page = await esxPage();
  for (const width of [390, 1280]) {
    // Loaded at this width: the menu of a computer would stay open over the page.
    await page.setViewportSize({ width, height: 900 });
    await page.reload();
    await page.locator("#cee-esx").waitFor();
    const covered = await page.evaluate(() => [...document.querySelectorAll("#cee-esx :is(button, [role=slider], [role=spinbutton], [role=application])")]
      .filter(node => {
        const r = node.getBoundingClientRect();
        const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
        return !node.contains(hit);
      }).map(node => node.id));
    assert.deepEqual(covered, [], `${width} px wide`);
  }
  assert.deepEqual(page.errors, []);
});

test("axe: the ESX-1's front, off and running, has no serious or critical violation", async () => {
  const page = await esxPage();
  assert.deepEqual(await severeViolations(page), [], "off, the firmware on the display");
  await page.click("#cee-esx-power");
  await page.waitForFunction(() => document.querySelector("#cee-esx").dataset.power === "on");
  await page.waitForFunction(() => document.querySelector("#cee-esx-pattern").dataset.lit === "on");
  assert.deepEqual(await severeViolations(page), [], "running, lit keys and LEDs, the symbols of the display");
});

const esxZip = () => makeZip([
  { name: "__MACOSX/ESX_V102/._ESX0102N.BSS", bytes: Uint8Array.of(1) },
  { name: "ESX_V102/ESX_102_HowTo.pdf", bytes: Uint8Array.of(9) },
  ...Object.entries(FILES).map(([kind, bytes]) => ({ name: `ESX_V102/ESX0102.${kind}`, bytes, method: 8 })),
]);

/** The page as the app shows it, linked to both stand-ins; Korg's server fails once, then answers with `zips`[device]. */
async function appPage(zips) {
  for (const context of h.browser.contexts()) await context.close();
  e2.seen.firmware = 0;
  esx.reset();
  const page = await h.page();
  await page.addInitScript(coded => {
    window.__korgAsked = [];
    window.__TAURI__ = { core: { invoke: async (command, args) => {
      if (command !== "korg_firmware") return null;
      window.__korgAsked.push(args.device);
      if (window.__korgAsked.length === 1) throw new Error("no net");
      return Uint8Array.from(atob(coded[args.device]), c => c.charCodeAt(0)).buffer;
    } } };
  }, Object.fromEntries(Object.entries(zips).map(([device, zip]) => [device, Buffer.from(zip).toString("base64")])));
  await page.goto(link());
  await page.locator("#cee-e2").waitFor();
  return page;
}

test("esx: switched on without its files, the ESX-1 offers Korg's firmware in the app and starts with it", async () => {
  const page = await appPage({ esx: esxZip() });
  await pickModel(page, "esx");
  await page.click("#cee-esx-power");
  const dialog = page.locator("#cee-emu-firmware");
  await dialog.waitFor();
  assert.equal(await page.locator("#cee-emu-firmware-device").isVisible(), false, "one ESX-1, nothing to choose");
  assert.equal(await page.getAttribute("#cee-emu-firmware-licence", "href"), KORG_DOWNLOADS.esx.page);
  assert.deepEqual(await severeViolations(page), []);
  assert.deepEqual(await page.evaluate(() => window.__korgAsked), [], "nothing is loaded before the button");
  await page.click("#cee-emu-firmware-load");
  await page.locator("#cee-emu-firmware-note", { hasText: "no net" }).waitFor();
  await page.click("#cee-emu-firmware-load");
  await dialog.waitFor({ state: "hidden" });
  await page.locator("#cee-emu-status", { hasText: "läuft" }).waitFor();
  assert.deepEqual(await page.evaluate(() => window.__korgAsked), ["esx", "esx"]);
  assert.equal(await page.getAttribute("#cee-esx", "data-power"), "on");
  assert.deepEqual(page.errors, []);
});

test("emulator: the Electribe 2 without a firmware asks which one it is and starts with Korg's of that one", async () => {
  const page = await appPage({ blue: makeZip([{ name: "electribe_system_v202/SYSTEM.VSB", bytes: await makeFirmware(), method: 8 }]) });
  await page.click("#cee-e2-power");
  await page.locator("#cee-emu-firmware").waitFor();
  assert.equal(await page.getAttribute("#cee-emu-firmware-licence", "href"), KORG_DOWNLOADS.red.page, "the red one first");
  await page.locator("#cee-emu-firmware-device label", { hasText: "blau" }).click();
  assert.equal(await page.getAttribute("#cee-emu-firmware-licence", "href"), KORG_DOWNLOADS.blue.page);
  await page.click("#cee-emu-firmware-load");
  await page.locator("#cee-emu-firmware-note", { hasText: "no net" }).waitFor();
  await page.click("#cee-emu-firmware-load");
  await page.locator("#cee-emu-status", { hasText: "läuft" }).waitFor();
  assert.deepEqual(await page.evaluate(() => window.__korgAsked), ["blue", "blue"]);
  assert.equal(e2.seen.firmware, 0x200100);
  assert.deepEqual(page.errors, []);
});

test("esx: in the browser the dialog has Korg's zip downloaded and starts with the zip once it is chosen", async () => {
  for (const context of h.browser.contexts()) await context.close();
  esx.reset();
  const page = await h.page();
  await page.context().route("https://cdn.korg.com/**", route => route.fulfill({ status: 200, contentType: "text/plain", body: "zip" }));
  await page.goto(link());
  await pickModel(page, "esx");
  await page.click("#cee-esx-power");
  await page.locator("#cee-emu-firmware-load", { hasText: "Von Korg herunterladen" }).waitFor();
  const [popup] = await Promise.all([page.waitForEvent("popup"), page.click("#cee-emu-firmware-load")]);
  await popup.close();
  await page.locator("#cee-emu-firmware-note", { hasText: "Dein Browser lädt das Zip" }).waitFor();
  const [chooser] = await Promise.all([page.waitForEvent("filechooser"), page.click("#cee-emu-firmware-own")]);
  await chooser.setFiles(h.file("other.zip", makeZip([{ name: "readme.txt", bytes: Uint8Array.of(1) }])));
  await page.locator("#app-toasts .cee-toast.err", { hasText: "In other.zip ist keine Firmware" }).waitFor();
  assert.equal(await page.locator("#cee-emu-firmware").isVisible(), true, "a file that does not fit leaves the dialog open");
  await page.setInputFiles("#cee-emu-vsb", h.file("ESX_V102.zip", esxZip()));
  await page.locator("#cee-emu-firmware").waitFor({ state: "hidden" });
  await page.locator("#cee-emu-status", { hasText: "läuft" }).waitFor();
  assert.deepEqual(page.errors, []);
});
