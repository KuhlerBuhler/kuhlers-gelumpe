import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { setUp } from "./harness.mjs";

// Files from app to app (site/app/nearby.mjs) in Chrome: the app side is played here, its states are those of src-tauri/src/nearby/commands.rs.
let h;
before(async () => { h = await setUp(); });
after(async () => { await h.tearDown(); });

const PHONE = { id: "p1", name: "Pascals Handy" };
const FILE = { name: "SYSTEM.VSB", mimeType: "application/octet-stream", buffer: Buffer.from("made up firmware") };

async function open({ mobile = false, supported = true, off = false } = {}) {
  const page = await h.page();
  await page.addInitScript(({ mobile, supported, off }) => {
    if (mobile) window.__GELUMPE_MOBILE = true;
    const app = window.__app = { calls: [], sent: null, off, state: { supported, found: null, receiving: false, transfer: null } };
    app.step = change => { app.state.transfer = { sends: true, step: "connecting", peer: "", platform: "", code: null, name: "", size: 0, done: 0, why: null, ...app.state.transfer, ...change }; };
    const running = () => app.state.transfer && !["done", "failed"].includes(app.state.transfer.step);
    window.__TAURI__ = { core: { Channel: class {}, invoke: async (command, args, options) => {
      if (command === "nearby_state") return structuredClone(app.state);
      if (!command.startsWith("nearby_")) throw new Error(command);
      app.calls.push(args instanceof Uint8Array ? command : `${command} ${JSON.stringify(args ?? null)}`);
      if (command === "nearby_look") { if (args.on && app.off) throw "off"; app.state.found = args.on ? [] : null; }
      if (command === "nearby_receive") { if (args.on && app.off) throw "off"; app.state.receiving = args.on; }
      if (command === "nearby_send") { app.sent = { text: new TextDecoder().decode(args), ...options.headers }; app.step({ sends: true, name: decodeURIComponent(options.headers["x-file-name"]), size: args.length }); }
      if (command === "nearby_close") { if (running()) app.step({ step: "failed", why: "cancelled" }); else app.state.transfer = null; }
    } } };
  }, { mobile, supported, off });
  await page.goto(h.url);
  await page.waitForFunction(() => document.documentElement.dataset.ceeReady === "1");
  return page;
}
const step = (page, change) => page.evaluate(c => window.__app.step(c), change);
const calls = (page, command) => page.evaluate(c => window.__app.calls.filter(line => line.startsWith(c)), command);
const says = (page, text) => page.locator("#cee-nearby-dialog[open]", { hasText: text }).waitFor();
const onPage = async options => { const page = await open(options); await page.evaluate(() => document.querySelector("#cee-tab-settings").click()); return page; };

test("without the app, or where it has no radio, nothing of it shows", async () => {
  const web = await h.page();
  await web.goto(h.url);
  await web.waitForFunction(() => document.documentElement.dataset.ceeReady === "1");
  assert.equal(await web.locator("#cee-nearby").count(), 0);
  assert.equal(await web.locator("#cee-patch-send").evaluate(b => b.hidden), true);
  const windows = await open({ supported: false });
  assert.equal(await windows.locator("#cee-nearby").count(), 0);
});

test("a picked file goes to the tapped device after the digits were compared", async () => {
  const page = await onPage();
  await page.setInputFiles("#cee-nearby-pick", FILE);
  await says(page, "SYSTEM.VSB, 16 B");
  await page.evaluate(found => { window.__app.state.found = [found]; }, PHONE);
  await page.click("#cee-nearby-devices button");
  await says(page, "Verbinde mit Pascals Handy");
  assert.deepEqual(await page.evaluate(() => window.__app.sent), { text: "made up firmware", "x-file-name": "SYSTEM.VSB", "x-nearby-id": "p1" });
  await step(page, { step: "code", code: "012345", peer: "Pascals Handy" });
  await says(page, "012 345");
  await page.click("#cee-nearby-yes");
  assert.deepEqual(await calls(page, "nearby_answer"), ['nearby_answer {"yes":true}']);
  await step(page, { step: "moving", done: 4 });
  await page.locator("#cee-nearby-job [role=progressbar][aria-valuenow='25']").waitFor();
  await step(page, { step: "done", done: 16 });
  await says(page, "SYSTEM.VSB ist bei Pascals Handy angekommen");
  await page.click("#cee-nearby-done");
  await page.locator("#cee-nearby-dialog").waitFor({ state: "hidden" });
  assert.equal((await calls(page, "nearby_look")).at(-1), 'nearby_look {"on":false}');
});

test("a cancelled transfer says so and can be tried again with the same file", async () => {
  const page = await onPage();
  await page.setInputFiles("#cee-nearby-pick", FILE);
  await says(page, "SYSTEM.VSB, 16 B");
  await page.evaluate(found => { window.__app.state.found = [found]; }, PHONE);
  await page.click("#cee-nearby-devices button");
  await step(page, { step: "moving", peer: "Pascals Handy", done: 4 });
  await page.click("#cee-nearby-cancel");
  await says(page, "Abgebrochen.");
  await page.click("#cee-nearby-again");
  await says(page, "SYSTEM.VSB, 16 B");
});

test("with Bluetooth off the search says what to do", async () => {
  const page = await onPage({ off: true });
  await page.setInputFiles("#cee-nearby-pick", FILE);
  await says(page, "Bluetooth ist aus");
  await page.evaluate(() => { window.__app.off = false; });
  await page.click("#cee-nearby-again");
  await says(page, "Suche Geräte in der Nähe");
});

test("a file for this device opens the question over any page, and nothing is taken without a yes", async () => {
  const page = await onPage();
  await page.click(".ui-switch:has(#cee-nearby-receive)");
  await page.waitForFunction(() => window.__app.state.receiving);
  await page.click("#cee-tab-start");
  await step(page, { sends: false, step: "code", code: "012345", peer: "Pascals Handy" });
  await says(page, "Pascals Handy möchte sich verbinden");
  assert.equal(await page.locator("#cee-nearby-yes").count(), 0);
  await step(page, { step: "offer", name: "SYSTEM.VSB", size: 2_097_152 });
  await says(page, "SYSTEM.VSB, 2 MB");
  assert.deepEqual(await calls(page, "nearby_answer"), []);
  await page.click("#cee-nearby-yes");
  await step(page, { step: "done" });
  await says(page, "SYSTEM.VSB liegt im Ordner Downloads");
  assert.equal(await page.locator("#cee-nearby-show").count(), 1);
});

test("the switch for receiving outlives a restart, and falls back when Bluetooth is off", async () => {
  const page = await onPage();
  await page.click(".ui-switch:has(#cee-nearby-receive)");
  await page.waitForFunction(() => window.__app.state.receiving);
  await page.reload();
  await page.waitForFunction(() => window.__app?.state.receiving);
  const off = await onPage({ off: true });
  await off.click(".ui-switch:has(#cee-nearby-receive)");
  await off.locator("#app-toasts .cee-toast", { hasText: "Bluetooth ist aus" }).first().waitFor();
  assert.equal(await off.locator("#cee-nearby-receive").isChecked(), false);
});
