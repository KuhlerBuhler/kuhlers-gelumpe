import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { setUp } from "./harness.mjs";
import { fakeService, TOKEN } from "./support/fake-emu.mjs";

// A phone steers the emulator of a computer (site/app/steer.mjs): two pages, joined by a line played here. The app side's states are those of
// src-tauri/src/nearby/commands.rs.
let h;
let fake;
before(async () => { h = await setUp(); fake = await fakeService(new URL(h.url).origin, { sdDir: h.dir }); });
after(async () => { fake.server.closeAllConnections?.(); fake.server.close(); await h.tearDown(); });

const MAC = { id: "m1", name: "Pascals Mac" };

async function open({ mobile = false, link = "" } = {}) {
  const page = await h.page();
  page.line = null;                  // the other page
  await page.exposeFunction("__pass", async text => {
    if (!page.line) return false;
    await page.line.evaluate(t => window.__app.hear?.(t), text);
    return true;
  });
  await page.addInitScript(({ mobile }) => {
    if (mobile) window.__GELUMPE_MOBILE = true;
    const app = window.__app = { calls: [], state: { supported: true, found: null, receiving: false, hosting: false, transfer: null } };
    app.step = change => { app.state.transfer = { sends: true, steers: false, step: "connecting", peer: "", platform: "", code: null, name: "", size: 0, done: 0, why: null, ...app.state.transfer, ...change }; };
    const running = () => app.state.transfer && !["done", "failed"].includes(app.state.transfer.step);
    window.__TAURI__ = { core: { Channel: class {}, invoke: async (command, args) => {
      if (command === "nearby_state") return structuredClone(app.state);
      if (!command.startsWith("nearby_")) throw new Error(command);
      if (command === "nearby_listen") { app.hear = text => args.page.onmessage(text); return null; }
      if (command === "nearby_pass") return window.__pass(args.text);
      app.calls.push(`${command} ${JSON.stringify(args ?? null)}`);
      if (command === "nearby_look") app.state.found = args.on ? [] : null;
      if (command === "nearby_host") app.state.hosting = args.on;
      if (command === "nearby_steer") app.step({ steers: true });
      if (command === "nearby_close") { if (running()) app.step({ step: "failed", why: "cancelled" }); else app.state.transfer = null; }
      return null;
    } } };
  }, { mobile });
  await page.goto(h.url + link);
  await page.waitForFunction(() => document.documentElement.dataset.ceeReady === "1");
  return page;
}
const step = (page, change) => page.evaluate(c => window.__app.step(c), change);
const calls = (page, command) => page.evaluate(c => window.__app.calls.filter(line => line.startsWith(c)), command);
const says = (page, text) => page.locator("#cee-nearby-dialog[open]", { hasText: text }).waitFor();
const toasts = (page, text) => page.locator("#app-toasts .cee-toast", { hasText: text }).first().waitFor();
const pixel = (page, x, y) => page.evaluate(([px, py]) => Array.from(document.querySelector("#cee-emu-lcd").getContext("2d").getImageData(px, py, 1, 1).data.slice(0, 3)), [x, y]);

/** Opens the settings of the emulator page. */
async function settings(page) {
  await page.evaluate(() => document.querySelector("#cee-tab-emu").click());
  await page.click("#cee-sd-menu-button");
}

/** The phone's page after the choice of the computer, before anything is asked. */
async function chosen(page) {
  await settings(page);
  await page.click("#cee-nearby-steer");
  await says(page, "Suche Computer in der Nähe");
  await page.evaluate(found => { window.__app.state.found = [found]; }, MAC);
  await page.click("#cee-nearby-devices button");
  await says(page, "Verbinde mit Pascals Mac");
}

test("a phone shows the emulator of a computer and plays it", async () => {
  const mac = await open({ link: `#emu=${fake.port}:${TOKEN}` });
  await mac.setInputFiles("#cee-emu-vsb", h.file("system.vsb", new Uint8Array(0x200100)));
  await mac.locator("#cee-emu-vsb ~ .ui-dropzone-files", { hasText: "erkannt" }).waitFor();
  await mac.click("#cee-e2-power");
  await mac.waitForFunction(() => document.querySelector("#cee-e2").dataset.power === "on");
  await settings(mac);
  await mac.click(".ui-switch:has(#cee-nearby-host)");
  const phone = await open({ mobile: true });
  await chosen(phone);
  [mac.line, phone.line] = [phone, mac];
  await step(mac, { sends: false, steers: true, step: "steering", peer: "Handy" });
  await step(phone, { step: "steering", peer: "Pascals Mac" });
  await toasts(mac, "Handy steuert jetzt");
  await toasts(phone, "Du steuerst Pascals Mac");
  await phone.locator("#cee-nearby-dialog").waitFor({ state: "hidden" });
  await phone.waitForFunction(() => document.querySelector("#cee-e2").dataset.power === "on");
  await phone.waitForFunction(() => { const at = x => document.querySelector("#cee-emu-lcd").getContext("2d").getImageData(x, 0, 1, 1).data.join(); return at(0) !== at(1); });
  assert.deepEqual(await pixel(phone, 127, 7), await pixel(phone, 0, 0));

  fake.seen.inputs.length = 0;
  const pad = phone.locator("#cee-e2 .cee-e2-pad").first();
  await pad.dispatchEvent("pointerdown", { pointerId: 1, button: 0 });
  while (!fake.seen.inputs.length) await new Promise(r => setTimeout(r, 20));
  assert.equal(fake.seen.inputs[0].down, true);
  // The phone goes away with the pad down.
  await step(mac, { step: "failed", why: "silent" });
  await step(phone, { step: "failed", why: "lost" });
  while (fake.seen.inputs.at(-1).down) await new Promise(r => setTimeout(r, 20));
  await toasts(mac, "Handy steuert nicht mehr");
  assert.equal(await mac.locator("#cee-nearby-dialog").isVisible(), false);
  await says(phone, "Die Verbindung ist abgerissen");
  assert.equal(await phone.locator("#cee-nearby-steer").textContent(), "Electribe am Computer steuern");
  await phone.click("#cee-nearby-again");
  await says(phone, "Suche Computer in der Nähe");
  assert.deepEqual([...mac.errors, ...phone.errors], []);
});

test("the phone ends it in the settings of the page, and a computer that says no is told apart", async () => {
  const phone = await open({ mobile: true });
  await chosen(phone);
  await step(phone, { step: "steering", peer: "Pascals Mac" });
  await phone.locator("#cee-nearby-dialog").waitFor({ state: "hidden" });
  await settings(phone);
  await phone.locator("#cee-nearby-steer", { hasText: "Steuern beenden" }).click();
  await phone.waitForFunction(() => !window.__app.state.transfer);
  assert.equal(await phone.locator("#cee-nearby-dialog").isVisible(), false);
  await chosen(phone);
  await step(phone, { step: "failed", why: "declined", peer: "Pascals Mac" });
  await says(phone, "Pascals Mac lässt sich gerade nicht steuern");
});

test("the computer asks before a phone steers, and the switch outlives a restart and ends it", async () => {
  const mac = await open();
  await settings(mac);
  assert.equal(await mac.locator("#cee-nearby-steer").count(), 0);
  await mac.click(".ui-switch:has(#cee-nearby-host)");
  await mac.waitForFunction(() => window.__app.state.hosting);
  await mac.reload();
  await mac.waitForFunction(() => window.__app?.state.hosting);
  await step(mac, { sends: false, step: "code", code: "012345", peer: "Handy" });
  await says(mac, "Handy möchte sich verbinden");
  await step(mac, { step: "allow", steers: true });
  await says(mac, "Handy möchte die Electribe an diesem Computer steuern");
  await says(mac, "012 345");
  assert.deepEqual(await calls(mac, "nearby_answer"), []);
  await mac.click("#cee-nearby-yes");
  assert.deepEqual(await calls(mac, "nearby_answer"), ['nearby_answer {"yes":true}']);
  await step(mac, { step: "steering" });
  await toasts(mac, "Handy steuert jetzt");
  await settings(mac);
  await mac.click(".ui-switch:has(#cee-nearby-host)");
  await toasts(mac, "Handy steuert nicht mehr");
  assert.equal(await mac.evaluate(() => window.__app.state.hosting), false);
});
