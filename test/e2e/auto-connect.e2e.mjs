import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { setUp, go, flipMode, sdMenu } from "./harness.mjs";
import { makeFirmware } from "../helpers.mjs";

let h;
before(async () => { h = await setUp(); h.file("system.vsb", await makeFirmware()); });
after(async () => { await h.tearDown(); });

const waitState = (page, want) => page.waitForFunction(w => document.querySelector("#cee-usb")?.dataset.state === w, want);

/** The simulated Electribe as Web MIDI ports, MIDI allowed once it is in place; `__pull` and `__plug` move the cable. */
async function plugged() {
  const page = await h.page({ device: true, autoConnect: true });
  await page.addInitScript(() => {
    const query = navigator.permissions.query.bind(navigator.permissions);
    navigator.permissions.query = async d => (d.name === "midi" ? { state: window.__ceeSim ? "granted" : "prompt" } : query(d));
    window.__pull = () => {
      const { access } = window.__ceeSim;
      window.__ports = [access.inputs.get("sim-in"), access.outputs.get("sim-out")];
      access.inputs.clear();
      access.outputs.clear();
      for (const port of window.__ports) port.state = "disconnected";
      access.onstatechange?.({ port: window.__ports[1] });
    };
    window.__plug = () => {
      const { access } = window.__ceeSim;
      const [input, output] = window.__ports;
      input.state = output.state = "connected";
      access.inputs.set(input.id, input);
      access.outputs.set(output.id, output);
    };
    // Whether the page ever said "connected" while the switch "Echtes Gerät" was still off.
    window.__gap = false;
    new MutationObserver(() => {
      const ok = document.querySelector(".cee-device-status .cee-state[data-tone=ok]");
      if (ok && !document.querySelector("#cee-mode-switch")?.checked) window.__gap = true;
    }).observe(document, { subtree: true, childList: true, characterData: true });
  });
  await page.goto(h.url);
  await page.evaluate(() => window.__ceeStubReady);
  return page;
}

test("with Emulator as the mode a plugged-in Electribe is left alone; Echtes Gerät connects it; a fresh start begins with the switch off again", async () => {
  const page = await plugged();
  await waitState(page, "present");
  await page.waitForTimeout(4000);
  assert.equal(await page.locator("#cee-usb").getAttribute("data-state"), "present");
  await go(page, "device");
  await waitState(page, "connected");
  await page.reload();
  await page.evaluate(() => window.__ceeStubReady);
  await waitState(page, "present");
  await page.waitForTimeout(4000);
  assert.equal(await page.locator("#cee-usb").getAttribute("data-state"), "present", "a fresh start does not connect by itself");
  assert.equal(await switchOn(page), false, "the switch starts off");
  assert.deepEqual(page.errors, []);
});

test("a stored device choice from an earlier start is ignored: the switch is off and no session runs until it is turned on", async () => {
  const page = await h.page({ device: true, autoConnect: true });
  await page.addInitScript(() => {
    localStorage.setItem("cee.mode", "device");
    const query = navigator.permissions.query.bind(navigator.permissions);
    navigator.permissions.query = async d => (d.name === "midi" ? { state: window.__ceeSim ? "granted" : "prompt" } : query(d));
  });
  await page.goto(h.url);
  await page.evaluate(() => window.__ceeStubReady);
  await waitState(page, "present");
  await page.waitForTimeout(4000);
  assert.equal(await page.locator("#cee-usb").getAttribute("data-state"), "present");
  assert.equal(await switchOn(page), false);
  await go(page, "device");
  await waitState(page, "connected");
  assert.equal(await switchOn(page), true);
  assert.deepEqual(page.errors, []);
});

test("the real-device switch stays off and says so while no Electribe is on the cable", async () => {
  const page = await plugged();
  await waitState(page, "present");
  await page.evaluate(() => window.__pull());
  await waitState(page, "absent");
  await page.goto(`${h.url}#emu`);
  await page.evaluate(() => window.__ceeStubReady);
  await flipMode(page);
  await page.locator(".cee-toast .cee-toast-text", { hasText: "Keine Electribe verbunden." }).waitFor();
  assert.equal(await page.locator("#cee-mode-switch").isChecked(), false, "the switch springs back");
  assert.equal(await page.locator("#cee-area-emu").isVisible(), true, "still on the emulator");
  assert.equal(await page.getAttribute("#cee-tab-emu", "data-active"), null);
  await page.evaluate(() => window.__plug());
  await waitState(page, "present");
  await flipMode(page);
  assert.equal(await page.locator("#cee-mode-switch").isChecked(), true, "with the Electribe back the switch holds");
  assert.deepEqual(page.errors, []);
});

const autoSetting = page => page.evaluate(() => JSON.parse(localStorage.getItem("cee.settings") ?? "{}").autoConnect);
const pullAndPlug = async page => {
  await page.evaluate(() => window.__pull());
  await waitState(page, "absent");
  await page.evaluate(() => window.__plug());
};

const switchOn = page => page.locator("#cee-mode-switch").isChecked();

test("a plugged-in Electribe connects with the switch; a pull turns the switch off, the Electribe back turns it on again", async () => {
  const page = await plugged();
  await go(page, "device");
  await waitState(page, "connected");
  await page.waitForFunction(() => document.querySelector(".cee-device-status")?.textContent.includes("verbunden"));
  assert.equal(await page.locator("#cee-nav-state").textContent(), "", "the bar says nothing about the connection, the switch shows it");
  assert.equal(await page.locator("#cee-nav-state").getByRole("button").count(), 0, "no connect or disconnect button: the switch is the connection");
  assert.equal(await page.evaluate(() => window.__gap), false, "the switch turns with the session, not later");

  await page.evaluate(() => window.__pull());
  await waitState(page, "absent");
  await page.locator("#cee-mode-switch:not(:checked)").waitFor({ state: "attached" });
  assert.equal(await page.locator("#cee-area-emu #cee-e2").isVisible(), true, "the emulator page is back");
  await sdMenu(page);
  await page.locator("#cee-mode-switch").click({ force: true });
  await page.locator(".cee-toast .cee-toast-text", { hasText: "Keine Electribe verbunden." }).waitFor();
  assert.equal(await page.locator("#cee-mode-switch").isChecked(), false);
  assert.equal(await page.locator("#cee-sd-menu").isVisible(), true, "a refused switch leaves the menu open");
  await page.keyboard.press("Escape");
  await page.evaluate(() => window.__plug());
  await waitState(page, "connected");
  await page.locator("#cee-mode-switch:checked").waitFor({ state: "attached" });
  assert.equal(await page.evaluate(() => window.__gap), false);
  assert.deepEqual(page.errors, []);
});

test("switching off leaves Automatisch verbinden on; the Electribe stays alone until the switch is on again", async () => {
  const page = await plugged();
  await go(page, "device");
  await waitState(page, "connected");

  await go(page, "emu");
  await waitState(page, "present");
  assert.equal(await switchOn(page), false);
  assert.notEqual(await autoSetting(page), false, "the setting stays on");
  assert.equal(await page.locator("#cee-set-autoConnect").isChecked(), true, "the settings page shows it on");

  await pullAndPlug(page);
  await waitState(page, "present");
  await page.waitForTimeout(4000);
  assert.equal(await page.locator("#cee-usb").getAttribute("data-state"), "present", "no automatic connect while the switch is off, also after a pull");

  await go(page, "device");
  await waitState(page, "connected");
  await pullAndPlug(page);
  await waitState(page, "connected");
  assert.equal(await switchOn(page), true, "on again, it connects by itself after a pull");
  assert.deepEqual(page.errors, []);
});

test("Automatisch verbinden turned off in the settings: the switch still connects, but a pull leaves the Electribe alone", async () => {
  const page = await plugged();
  await page.evaluate(() => document.querySelector("#cee-set-autoConnect").click());
  assert.equal(await autoSetting(page), false);
  await go(page, "device");
  await waitState(page, "connected");
  assert.equal(await autoSetting(page), false, "connecting does not touch the setting");
  await pullAndPlug(page);
  await waitState(page, "present");
  await page.waitForTimeout(4000);
  assert.equal(await page.locator("#cee-usb").getAttribute("data-state"), "present");
  assert.equal(await switchOn(page), false);
  assert.deepEqual(page.errors, []);
});

test("a device that never answers: turning the switch on says so once and the switch goes back off", async () => {
  const page = await h.page({ autoConnect: true });
  await page.addInitScript(() => {
    const port = (id, type) => ({ id, type, name: "electribe2 sampler", state: "connected", open: async () => { throw new Error("Port belegt"); }, close: async () => {} });
    const access = { inputs: new Map([["i", port("i", "input")]]), outputs: new Map([["o", port("o", "output")]]), addEventListener() {}, onstatechange: null };
    navigator.requestMIDIAccess = async () => access;
    const query = navigator.permissions.query.bind(navigator.permissions);
    navigator.permissions.query = async d => (d.name === "midi" ? { state: "granted" } : query(d));
  });
  await page.goto(h.url);
  await waitState(page, "present");
  await go(page, "device");
  await page.locator(".cee-toast .cee-toast-text", { hasText: "Die Electribe antwortet nicht." }).waitFor();
  await page.locator("#cee-mode-switch:not(:checked)").waitFor({ state: "attached" });
  await page.waitForTimeout(8000);
  assert.equal(await page.locator(".cee-toast.err").count(), 1, "one message, no series of retries");
});

/** `__dead`: the ports stay listed, but nothing comes back until they are opened anew, or not at all with `__asleep`. */
const deaf = page => page.evaluate(() => {
  const { access } = window.__ceeSim;
  const out = access.outputs.get("sim-out");
  const { send, open } = out;
  window.__opens = 0;
  window.__dead = true;
  out.send = bytes => { if (!window.__dead && !window.__asleep) return send(bytes); };
  out.open = async function () { window.__opens++; window.__dead = false; return open.call(this); };
});

test("a listed port that went dead is opened anew by itself and the switch stays on", async () => {
  const page = await plugged();
  await go(page, "device");
  await waitState(page, "connected");
  await deaf(page);
  await page.waitForFunction(() => window.__opens === 1 && !window.__dead, null, { timeout: 40_000 });
  await page.waitForTimeout(3000);
  assert.equal(await switchOn(page), true);
  assert.equal(await page.locator("#cee-usb").getAttribute("data-state"), "connected");
  assert.equal(await page.evaluate(() => window.__opens), 1, "one new connection, no series");
  assert.equal(await page.locator(".cee-toast.err").count(), 0);
  assert.deepEqual(page.errors, []);
});

test("an Electribe that stays silent: the USB state and the switch say so, no series of attempts", async () => {
  const page = await plugged();
  await go(page, "device");
  await waitState(page, "connected");
  await page.evaluate(() => { window.__asleep = true; });
  await deaf(page);
  await page.waitForFunction(() => document.querySelector("#cee-usb").dataset.state === "silent", null, { timeout: 40_000 });
  await page.locator(".cee-toast .cee-toast-text", { hasText: "Die Electribe antwortet nicht mehr." }).waitFor();
  assert.equal(await switchOn(page), false);
  assert.equal(await page.locator("#cee-usb").getAttribute("data-tone"), "off");
  await page.waitForTimeout(8000);
  assert.equal(await page.evaluate(() => window.__opens), 1);
  await page.evaluate(() => { window.__asleep = false; });
  await flipMode(page);
  await waitState(page, "connected");
  assert.deepEqual(page.errors, []);
});
