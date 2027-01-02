import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { setUp, go, disconnectReal } from "./harness.mjs";
import { makeFirmware, asStock } from "../helpers.mjs";
import { fakeService, TOKEN } from "./support/fake-emu.mjs";
import { signRemote } from "./support/remote-runtime.mjs";
import { ENCODER } from "../../src/remote.mjs";

let h;
let fake;
let firmware;
before(async () => {
  h = await setUp();
  fake = await fakeService(new URL(h.url).origin);
  firmware = await makeFirmware([]);
  h.file("system.vsb", firmware);
  h.file("remote.vsb", signRemote(Uint8Array.from(firmware)));
});
after(async () => {
  fake.server.closeAllConnections?.();
  fake.server.close();
  await h.tearDown();
});

const toast = (page, text, kind) => page.locator(`#app-toasts .cee-toast${kind ? `[data-kind=${kind}]` : ""}`, { hasText: text });
const connected = page => page.locator("#cee-usb[data-state=connected]");
const switchedOff = page => page.locator("#cee-mode-switch:not(:checked)").waitFor({ state: "attached" });

/** The real device (the Web MIDI stand-in); with `emulator` the page also gets the stand-in service. */
async function open({ emulator = false, run = false, query = "" } = {}) {
  const page = await h.page({ device: true });
  await page.goto(`${h.url}${query}${emulator ? `#emu=${fake.port}:${TOKEN}` : "#emu"}`);
  await page.evaluate(() => window.__ceeStubReady);
  if (run) {
    await page.setInputFiles("#cee-emu-vsb", h.file("system.vsb", firmware));
    await page.locator("#cee-emu-vsb ~ .ui-dropzone-files", { hasText: "erkannt" }).waitFor();
    await page.click("#cee-e2-power");
    await page.locator("#cee-emu-status", { hasText: "läuft" }).waitFor();
  }
  return page;
}

async function connect(page) {
  await go(page, "device");
  await connected(page).waitFor();
}

test("connected without an emulator: the switch off ends the connection and the emulator page is back", async () => {
  const page = await open();
  await connect(page);
  assert.equal(await connected(page).count(), 1);
  assert.equal(await page.locator("#cee-nav-state").textContent(), "", "the bar says nothing about the connection, the switch shows it");
  await disconnectReal(page);
  assert.equal(await connected(page).count(), 0);
  assert.equal(await page.locator("#app-toasts .cee-toast").count(), 0, "neither connecting nor switching off says anything");
  assert.equal(await page.evaluate(() => document.querySelector("#cee-rehearse-state").textContent), "", "the rehearsal line is gone with the connection");
  assert.equal(await page.locator("#cee-area-emu #cee-e2").isVisible(), true, "the drawing stays");
  assert.deepEqual(page.errors, []);
});

test("after switching off, the same device connects again with the switch", async () => {
  const page = await open();
  await connect(page);
  await disconnectReal(page);
  await connect(page);
  await disconnectReal(page);
  assert.deepEqual(page.errors, []);
});

test("no firmware while connected: the hint asks for SYSTEM.VSB and switching off still works", async () => {
  const page = await open();
  await connect(page);
  await page.locator("#cee-rehearse-state", { hasText: "noch keine Firmware" }).waitFor({ state: "attached" });
  assert.match(await page.locator("#cee-rehearse-state").textContent(), /SYSTEM\.VSB/);
  await disconnectReal(page);
});

test("connected: the drawing shows the real device's display only while the switch is on", async () => {
  const page = await open();
  await connect(page);
  await page.evaluate(() => {
    const d = window.__ceeSim.device;
    const locate = d.locate.bind(d);
    window.__ceeReads = 0;
    d.locate = (...args) => { window.__ceeReads++; return locate(...args); };
  });
  await page.waitForFunction(() => window.__ceeReads > 0, null, { timeout: 5000 });
  assert.equal(await page.locator("#cee-emu-lcd").isVisible(), true, "the display is not hidden as a switched-off emulator's");
  await go(page, "emu");
  await page.waitForTimeout(500);
  assert.equal(await page.locator("#cee-mode-switch").isChecked(), false);
  const reads = await page.evaluate(() => window.__ceeReads);
  await page.waitForTimeout(1500);
  assert.equal(await page.evaluate(() => window.__ceeReads), reads, "switch off: nothing is read from the real device any more");
  await page.locator("#cee-emu-offer").waitFor({ state: "visible" });
  assert.deepEqual(page.errors, []);
});

test("connected: a knob turned on the device turns in the drawing, and nothing goes back to the device", async () => {
  const page = await open({ query: "?remote&vsb=remote.vsb" });
  await page.evaluate(() => window.__ceeSim.device.panelMessage([2, 3, 0, 40]));
  await connect(page);
  const turnsTo = value => page.waitForFunction(v => document.querySelector("#cee-e2-resonance").getAttribute("aria-valuenow") === v, value, { timeout: 5000 });
  const angle = () => page.evaluate(() => Number(document.querySelector("#cee-e2-resonance").style.getPropertyValue("--cee-e2-angle")));
  await turnsTo("20");
  const before = await angle();
  await page.evaluate(() => window.__ceeSim.device.panelMessage([2, 3, 0, 255]));
  await turnsTo("127");
  assert.ok(await angle() > before, "the marker turns clockwise");
  assert.equal(await page.locator("#cee-e2-level").getAttribute("aria-valuenow"), "64", "a knob nobody turned stays");
  await page.locator("#cee-e2-resonance").press("ArrowDown");
  await page.waitForFunction(() => window.__ceeRemote.length > 0);
  assert.deepEqual(await page.evaluate(() => window.__ceeRemote), [{ message: [2, 3, 0, 252, 0] }], "the device got only what was turned in the drawing");
  assert.deepEqual(page.errors, []);
});

test("a start after a connected session: the switch is off and the real device stays out of the panel", async () => {
  const page = await open();
  await connect(page);
  await page.evaluate(() => history.replaceState(null, "", "#emu"));
  await page.reload();
  await page.evaluate(() => window.__ceeStubReady);
  await page.evaluate(() => { window.__ceeReads = 0; const d = window.__ceeSim.device; const locate = d.locate.bind(d); d.locate = (...a) => { window.__ceeReads++; return locate(...a); }; });
  await page.waitForTimeout(2500);
  assert.equal(await page.locator("#cee-mode-switch").isChecked(), false);
  assert.equal(await page.evaluate(() => window.__ceeReads), 0, "no reads of the real device on the Emulator page");
  assert.equal(await connected(page).count(), 0);
  assert.deepEqual(page.errors, []);
});

test("firmware chosen, emulator off: connecting starts it behind the drawing and the rehearsal goes on, the connection stays", async () => {
  const page = await open({ emulator: true });
  await page.setInputFiles("#cee-emu-vsb", h.file("system.vsb", firmware));
  await page.locator("#cee-emu-vsb ~ .ui-dropzone-files", { hasText: "erkannt" }).waitFor();
  await connect(page);
  await page.locator("#cee-rehearse-state", { hasText: "Probe im Emulator: an" }).waitFor({ state: "attached", timeout: 15_000 });
  assert.equal(await connected(page).count(), 1, "the Electribe stays connected");
  assert.equal(await page.locator("#cee-emu-status", { hasText: "läuft" }).count(), 1);
  assert.deepEqual(page.errors, []);
});

test("firmware chosen after connecting: the emulator starts then and the rehearsal goes on", async () => {
  const page = await open({ emulator: true });
  await connect(page);
  await page.locator("#cee-rehearse-state", { hasText: "noch keine Firmware" }).waitFor({ state: "attached" });
  await page.setInputFiles("#cee-emu-vsb", h.file("system.vsb", firmware));
  await page.locator("#cee-rehearse-state", { hasText: "Probe im Emulator: an" }).waitFor({ state: "attached", timeout: 15_000 });
  assert.equal(await connected(page).count(), 1);
  assert.deepEqual(page.errors, []);
});

test("Korg's original firmware in the emulator: connecting gives no error toast, the line says it plainly", async () => {
  const page = await open({ emulator: true });
  await page.setInputFiles("#cee-emu-vsb", h.file("stock.vsb", asStock(await makeFirmware([]))));
  await page.locator("#cee-emu-vsb ~ .ui-dropzone-files", { hasText: "erkannt" }).waitFor();
  await connect(page);
  await page.locator("#cee-rehearse-state", { hasText: "Original-Firmware" }).waitFor({ state: "attached", timeout: 15_000 });
  const line = await page.locator("#cee-rehearse-state").textContent();
  assert.ok(!line.includes("Es fehlt") && !line.includes("0x52"), "no long feature list");
  assert.equal(await page.locator("#app-toasts .cee-toast[data-kind=error]").count(), 0, "no error toast");
  assert.equal(await connected(page).count(), 1, "the Electribe stays connected");
});

test("the power key while connected asks first; Abbrechen keeps the connection", async () => {
  const page = await open({ emulator: true, run: true });
  await connect(page);
  await page.click("#cee-e2-power");
  const dialog = page.getByRole("button", { name: "Trennen und starten" });
  await dialog.waitFor();
  await page.keyboard.press("Escape");
  await dialog.waitFor({ state: "detached" });
  await go(page, "device");
  assert.equal(await connected(page).count(), 1, "still connected");
});

test("the power key while connected: Trennen und starten ends the connection and starts the emulator", async () => {
  const page = await open({ emulator: true });
  await page.setInputFiles("#cee-emu-vsb", h.file("system.vsb", firmware));
  await page.locator("#cee-emu-vsb ~ .ui-dropzone-files", { hasText: "erkannt" }).waitFor();
  await connect(page);
  await page.click("#cee-e2-power");
  await page.getByRole("button", { name: "Trennen und starten" }).click();
  await page.locator("#cee-emu-status", { hasText: "läuft" }).waitFor();
  await switchedOff(page);
  assert.equal(await page.locator("#cee-emu-lcd").isVisible(), true, "the display is there, not blank");
  assert.deepEqual(page.errors, []);
});

test("the power key while connected, no firmware chosen: the connection ends and the page says what is missing", async () => {
  const page = await open({ emulator: true });
  await connect(page);
  await page.click("#cee-e2-power");
  await page.getByRole("button", { name: "Trennen und starten" }).click();
  await toast(page, "Erst eine Firmware laden", "error").waitFor();
  assert.equal(await page.locator("#cee-emu-offer").isVisible(), true, "the display offers the firmware again");
  assert.equal(await page.locator("#cee-e2-power").isVisible(), true);
});

test("no emulator service at all: starting after Trennen says why it cannot start", async () => {
  const page = await open();
  await page.setInputFiles("#cee-emu-vsb", h.file("system.vsb", firmware));
  await page.locator("#cee-emu-vsb ~ .ui-dropzone-files", { hasText: "erkannt" }).waitFor();
  await connect(page);
  await page.click("#cee-e2-power");
  await page.getByRole("button", { name: "Trennen und starten" }).click();
  await toast(page, "Der Emulator läuft nicht", "error").waitFor();
  await switchedOff(page);
});

test("with a running emulator, switching off ends the rehearsal too and a new connection rehearses again", async () => {
  const page = await open({ emulator: true, run: true });
  await connect(page);
  await page.locator("#cee-rehearse-state", { hasText: "Probe im Emulator: an" }).waitFor({ timeout: 15_000 });
  await disconnectReal(page);
  assert.equal(await page.locator("#cee-rehearse-state").textContent(), "");
  await go(page, "device");
  await page.locator("#cee-rehearse-state", { hasText: "Probe im Emulator: an" }).waitFor({ timeout: 15_000 });
  assert.equal(await page.locator("#cee-emu-status", { hasText: "läuft" }).count(), 1, "the emulator kept running");
});

test("back from the real device, the drawing shows the emulator's LEDs, display and knobs of now", async () => {
  const page = await open({ emulator: true, run: true, query: "?remote&vsb=remote.vsb" });
  const lit = id => page.getAttribute(`#cee-e2-${id}`, "data-lit");
  const pixels = () => page.evaluate(() => {
    const c = document.querySelector("#cee-emu-lcd");
    return [...c.getContext("2d").getImageData(0, 0, c.width, c.height).data].join();
  });
  await page.waitForFunction(() => document.querySelector("#cee-e2-sequencer").dataset.lit === "on");
  const before = await pixels();
  await page.locator("#cee-e2-level").press("ArrowUp");
  await connect(page);
  await page.evaluate(() => window.__ceeSim.device.panelMessage([2, 3, 0, 40]));
  await page.waitForFunction(() => document.querySelector("#cee-e2-resonance").getAttribute("aria-valuenow") === "20", null, { timeout: 5000 });

  const us = ms => ms * 1000;
  fake.broadcast("leds", { 35: 255, 34: 255 });          // SEQUENCER and TRIGGER
  fake.broadcast("ledtrace", { now: us(5020), first: 1, changes: [[us(5010), us(5011), 35, 0]] });
  fake.broadcast("display", Buffer.alloc(1024).toString("base64"));
  await page.waitForTimeout(300);
  await disconnectReal(page);

  await page.waitForFunction(() => document.querySelector("#cee-e2-trigger").dataset.lit === "on", null, { timeout: 3000 });
  assert.equal(await lit("sequencer"), "off", "a change that came meanwhile counts");
  assert.notEqual(await pixels(), before, "the display is the one the emulator sent meanwhile");
  assert.equal(await page.getAttribute("#cee-e2-resonance", "aria-valuenow"), "64", "a knob turned on the real device stands where the emulator has it");
  assert.equal(await page.getAttribute("#cee-e2-level", "aria-valuenow"), "65");
  assert.deepEqual(page.errors, []);
});

test("unplugging while connected turns the switch off", async () => {
  const page = await open();
  await connect(page);
  await page.evaluate(() => {
    const out = window.__ceeSim.access.outputs.get("sim-out");
    out.state = "disconnected";
    window.__ceeSim.access.onstatechange?.({ port: out });
  });
  await switchedOff(page);
  assert.equal(await connected(page).count(), 0);
});

test("a device whose display cannot be read: the drawing says so instead of staying blank, and a tap disconnects", async () => {
  const page = await open({ query: "?noram" });
  await connect(page);
  const offer = page.locator("#cee-emu-offer");
  await offer.waitFor();
  assert.match(await offer.textContent(), /Electribe verbunden/);
  await offer.click();
  await page.getByRole("button", { name: "Trennen und starten" }).click();
  await page.locator("#cee-emu-offer", { hasText: "SYSTEM.VSB" }).waitFor();
  await switchedOff(page);
});

test("a device with the BLECH runtime: keys, pads, the dial and the touchpad of the drawing reach it in order", async () => {
  const page = await open({ query: "?remote&vsb=remote.vsb" });
  await connect(page);
  const got = n => page.waitForFunction(count => (window.__ceeRemote?.length ?? 0) >= count, n).then(() => page.evaluate(() => window.__ceeRemote));
  await page.click("#cee-e2-menu");
  await page.click("#cee-e2-pad5");
  assert.deepEqual(await got(4), [{ message: [0, 9, 1, 0, 0] }, { message: [0, 9, 0, 0, 0] }, { message: [4, 4, 0, 100, 1] }, { message: [4, 4, 0, 0, 0] }]);
  // Six clicks of the dial while the first is on its way add up: the device turns by six in all, never by more.
  await page.locator("#cee-e2-value").focus();
  for (let i = 0; i < 6; i++) await page.keyboard.press("ArrowUp");
  await page.waitForFunction(() => window.__ceeRemote.slice(4).reduce((n, c) => n + ((c.word >>> 16) & 0xff), 0) >= 6);
  const turns = (await page.evaluate(() => window.__ceeRemote.slice(4))).map(c => c.word);
  assert.ok(turns.every(w => (w & 0xff) === ENCODER && (w >> 8 & 0xff) === 0), JSON.stringify(turns));
  assert.equal(turns.reduce((n, w) => n + ((w >>> 16) & 0xff), 0), 6);
  assert.ok(turns.length <= 6);
  const before = (await page.evaluate(() => window.__ceeRemote.length));
  const pad = await page.locator("#cee-e2-touchpad").boundingBox();
  await page.mouse.move(pad.x + pad.width / 2, pad.y + pad.height / 2);
  await page.mouse.down();
  await page.mouse.up();
  const touch = (await got(before + 3)).slice(before);
  assert.deepEqual(touch[0], { message: [0, 0x22, 1, 0, 0] }, "the touch first");
  assert.equal(touch[1].message[0], 5, "then where");
  assert.deepEqual(touch.at(-1), { message: [0, 0x22, 0, 0, 0] }, "let go last");
  assert.equal(await page.locator("#app-toasts .cee-toast[data-kind=error]").count(), 0);
  assert.deepEqual(page.errors, []);
});

test("a device without the runtime's remote: the first press says why, and nothing more is tried on the next", async () => {
  const page = await open({ query: "?remote" });
  await connect(page);
  await page.click("#cee-e2-menu");
  await toast(page, "nimmt keine Tasten vom Rechner an").waitFor();
  assert.equal(await page.evaluate(() => window.__ceeRemote.length), 0);
});

test("a device whose RAM cannot be read: a press on the drawing says once why it cannot steer it", async () => {
  const page = await open({ query: "?noram" });
  await connect(page);
  await page.click("#cee-e2-pad1");
  await toast(page, "kein BLECHTRIBE").waitFor();
  await page.click("#cee-e2-pad2");
  assert.equal(await toast(page, "kein BLECHTRIBE").count(), 1);
});

async function typeCommand(page, code) {
  await go(page, "console");
  await page.fill("#cee-term-input", code);
  await page.press("#cee-term-input", "Enter");
  await page.locator(".cee-term-in", { hasText: `> ${code}` }).last().waitFor();
}

test("console with a real device and the emulator off: a key goes to the device and the console says so", async () => {
  const page = await open({ query: "?remote&vsb=remote.vsb" });
  await connect(page);
  const toasts = () => page.locator("#app-toasts .cee-toast").allTextContents();
  const known = await toasts();
  await typeCommand(page, 'KORG.press("menu")');
  await page.locator(".cee-term-out", { hasText: "menu gedrückt" }).waitFor();
  assert.deepEqual(await page.evaluate(() => window.__ceeRemote), [{ message: [0, 9, 1, 0, 0] }, { message: [0, 9, 0, 0, 0] }]);
  assert.deepEqual(await toasts(), known, "no toast for a console command");
  assert.deepEqual(page.errors, []);
});

test("console with a real device: a command that fails is a line in the console, not a toast", async () => {
  const page = await open({ query: "?remote" });
  await connect(page);
  const toasts = () => page.locator("#app-toasts .cee-toast").allTextContents();
  const known = await toasts();
  await typeCommand(page, 'KORG.press("menu")');
  await page.locator(".cee-term-error", { hasText: "nimmt keine Tasten vom Rechner an" }).waitFor();
  await typeCommand(page, "KORG.screen.set([])");
  await page.locator(".cee-term-error", { hasText: "Probe im Emulator" }).waitFor();
  assert.deepEqual(await toasts(), known, "no toast for a console command");
});

/** Where the app reads the display and a hash of what the drawing shows. */
const displayAt = page => page.evaluate(async () => (await import("/src/map/index.mjs")).BLOCKS.get("display").meta.sent);
const hash = () => {
  const c = document.querySelector("#cee-emu-lcd");
  const d = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
  let s = 0;
  for (let i = 0; i < d.length; i += 4) s = (s * 31 + d[i]) | 0;
  return s;
};
const drawn = page => page.evaluate(hash);
/** Waits until the drawing differs from the hash `before`. */
const redrawn = (page, before, timeout) => page.waitForFunction(`(${hash})() !== ${before}`, null, { polling: 20, timeout });
const fillDisplay = (page, at, v) => page.evaluate(([at, v]) => window.__ceeSim.device.poke(at, new Uint8Array(1024).fill(v)), [at, v]);

test("the drawing follows the device's display within a moment, and a read that changed nothing draws nothing", async () => {
  const page = await open({ query: "?latency=40" });
  await connect(page);
  const at = await displayAt(page);
  // The stand-in's image does not hold the screen state the sidebar polls (0xc03404c0), so it never answers and every poll blocks the line for the 3 s read timeout.
  await page.evaluate(() => {
    const d = window.__ceeSim.device;
    const locate = d.locate.bind(d);
    d.locate = (addr, length, what) => (addr === 0xc03404c0 ? { ok: true, buf: new Uint8Array(4), offset: 0 } : locate(addr, length, what));
  });
  // The first reads after connecting (the screen follower's among them) may take their time; the pace counts from then.
  const first = await drawn(page);
  await fillDisplay(page, at, 0x55);
  await redrawn(page, first, 10_000);
  for (const v of [0xff, 0x00, 0xaa]) {
    const before = await drawn(page);
    await fillDisplay(page, at, v);
    const start = Date.now();
    await redrawn(page, before, 5000);
    assert.ok(Date.now() - start < 700, `drawn after ${Date.now() - start} ms, not within the next read`);
  }
  await page.evaluate(() => {
    window.__ceeDraws = 0;
    const put = CanvasRenderingContext2D.prototype.putImageData;
    CanvasRenderingContext2D.prototype.putImageData = function (...args) {
      if (this.canvas.id === "cee-emu-lcd") window.__ceeDraws++;
      return put.apply(this, args);
    };
  });
  await page.waitForTimeout(1500);
  assert.equal(await page.evaluate(() => window.__ceeDraws), 0, "the same bytes are not drawn again");
  assert.equal(await page.locator("#cee-display-note").textContent(), "");
  assert.deepEqual(page.errors, []);
});

test("display reads that fail say once why the drawing stands still, and it follows again once they work", async () => {
  const page = await open({ query: "?remote" });
  await connect(page);
  const at = await displayAt(page);
  await page.evaluate(at => {
    const d = window.__ceeSim.device;
    const locate = d.locate.bind(d);
    d.locate = (addr, length, what) => (window.__ceeDisplayBroken && addr === at ? { ok: false } : locate(addr, length, what));
    window.__ceeDisplayBroken = true;
  }, at);
  const said = toast(page, "Das Display der Electribe kommt nicht mehr an", "error");
  await said.waitFor({ timeout: 10_000 });
  await page.waitForTimeout(2500);
  assert.equal(await said.count(), 1, "said once, not with every read");
  assert.match(await page.locator("#cee-display-note").textContent(), /letzte Bild/);
  const before = await drawn(page);
  await page.evaluate(() => { window.__ceeDisplayBroken = false; });
  await fillDisplay(page, at, 0xff);
  await page.waitForFunction(() => document.querySelector("#cee-display-note").textContent === "", null, { timeout: 5000 });
  assert.notEqual(await drawn(page), before, "the drawing follows again");
  assert.deepEqual(page.errors, []);
});
