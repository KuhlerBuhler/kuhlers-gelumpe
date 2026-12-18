import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { setUp, go } from "./harness.mjs";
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

test("with Emulator as the mode a plugged-in Electribe is left alone; Echtes Gerät connects it, also after a fresh start", async () => {
  const page = await plugged();
  await waitState(page, "present");
  await page.waitForTimeout(4000);
  assert.equal(await page.locator("#cee-usb").getAttribute("data-state"), "present");
  await go(page, "device");
  await waitState(page, "connected");
  await page.reload();
  await page.evaluate(() => window.__ceeStubReady);
  await waitState(page, "connected");
  await go(page, "emu");
  assert.deepEqual(page.errors, []);
});

test("the real-device switch stays off and says so while no Electribe is on the cable", async () => {
  const page = await plugged();
  await waitState(page, "present");
  await page.evaluate(() => window.__pull());
  await waitState(page, "absent");
  await page.goto(`${h.url}#emu`);
  await page.evaluate(() => window.__ceeStubReady);
  await page.locator("#cee-mode-switch").check({ force: true }).catch(() => {});
  await page.locator(".cee-toast .cee-toast-text", { hasText: "Keine Electribe verbunden." }).waitFor();
  assert.equal(await page.locator("#cee-mode-switch").isChecked(), false, "the switch springs back");
  assert.equal(await page.locator("#cee-area-emu").isVisible(), true, "still on the emulator");
  assert.equal(await page.getAttribute("#cee-tab-emu", "data-active"), null);
  await page.evaluate(() => window.__plug());
  await waitState(page, "present");
  await page.locator("#cee-mode-switch").check({ force: true });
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
  assert.equal(await page.locator("#cee-nav-state .cee-nav-fact").textContent(), "Gerät verbunden");
  assert.equal(await page.locator("#cee-nav-state").getByRole("button").count(), 0, "no connect or disconnect button: the switch is the connection");
  assert.equal(await page.evaluate(() => window.__gap), false, "the switch turns with the session, not later");

  await page.evaluate(() => window.__pull());
  await waitState(page, "absent");
  await page.locator("#cee-mode-switch:not(:checked)").waitFor({ state: "attached" });
  assert.equal(await page.locator("#cee-area-emu #cee-e2").isVisible(), true, "the emulator page is back");
  await page.evaluate(() => window.__plug());
  await waitState(page, "connected");
  await page.locator("#cee-mode-switch:checked").waitFor({ state: "attached" });
  await page.locator("#cee-nav-state .cee-nav-fact").waitFor();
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

test("a device that never answers gets three toasts, the last opens the MIDI diagnostics", async () => {
  const page = await h.page({ autoConnect: true });
  await page.addInitScript(() => {
    // The switch was left on: with the Electribe on the cable the app connects by itself.
    localStorage.setItem("cee.mode", "device");
    const port = (id, type) => ({ id, type, name: "electribe2 sampler", state: "connected", open: async () => { throw new Error("Port belegt"); }, close: async () => {} });
    const access = { inputs: new Map([["i", port("i", "input")]]), outputs: new Map([["o", port("o", "output")]]), addEventListener() {}, onstatechange: null };
    window.__opens = 0;
    navigator.requestMIDIAccess = async () => access;
    const query = navigator.permissions.query.bind(navigator.permissions);
    navigator.permissions.query = async d => (d.name === "midi" ? { state: "granted" } : query(d));
  });
  await page.goto(h.url);
  const toasts = page.locator(".cee-toast .cee-toast-text");
  await toasts.filter({ hasText: "Konnte nicht verbinden, versuche es erneut." }).waitFor();
  await toasts.filter({ hasText: "Immer noch keine Verbindung." }).waitFor();
  const last = page.locator(".cee-toast", { hasText: "Verbinden hat nicht geklappt." });
  await last.waitFor({ timeout: 20_000 });
  await page.waitForTimeout(8000);
  assert.equal(await page.locator(".cee-toast.err").count(), 1, "no fourth toast");
  assert.equal(await page.locator("#cee-mode-switch").isChecked(), false, "after giving up the switch is off, ready to try by hand");
  await last.locator(".cee-toast-action").click();
  await page.locator("#cee-area-settings:not([hidden]) #cee-midi").waitFor();
  await page.waitForFunction(() => document.activeElement?.id === "cee-midi-rescan");
});
