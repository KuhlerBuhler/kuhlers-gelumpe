import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { setUp } from "./harness.mjs";

// The page Recordings (site/app/recordings.mjs) in Chrome, with the desktop app's sound (src-tauri/src/sound.rs) played by the test.
let h;
before(async () => { h = await setUp(); });
after(async () => { await h.tearDown(); });

const quiet = { listening: false, recording: null, length: 0, level: 0, state: null, faults: { gaps: 0, lostFrames: 0, pausedMs: 0 }, lost: false, error: null };

async function open({ device = "ready", files = [], fail = null } = {}) {
  const page = await h.page();
  await page.addInitScript(({ quiet, device, files, fail }) => {
    window.__GELUMPE_APP = { usbSound: true };
    window.__calls = [];
    window.__sound = { ...quiet, device };
    window.__files = files;
    window.__TAURI__ = { core: { invoke: async (command, args) => {
      const s = window.__sound;
      if (command === "sound_state") {
        const now = structuredClone(s);
        if (s.lost) window.__sound = { ...quiet, device: "none" };
        return now;
      }
      if (command === "recordings_list") return { folder: "/music/GELUMPE", files: structuredClone(window.__files) };
      if (!/^(sound|recordings)_/.test(command)) return [];
      window.__calls.push([command, args]);
      if (fail && command.startsWith("sound_")) throw fail;
      if (command === "sound_listen") s.listening = args.on;
      if (command === "sound_record") Object.assign(s, { recording: args.name, length: 0 });
      if (command === "sound_record_stop") {
        const done = { name: s.recording, length: s.length, faults: s.faults, error: null };
        window.__files.unshift({ name: s.recording, bytes: 44 + s.length * 192, length: s.length, changed: 2 });
        Object.assign(s, { recording: null, length: 0 });
        return done;
      }
      if (command === "recordings_delete") window.__files = window.__files.filter(f => f.name !== args.name);
      return null;
    } } };
  }, { quiet, device, files, fail });
  await page.goto(h.url);
  await page.click("#cee-tab-recordings");
  return page;
}
const calls = page => page.evaluate(() => window.__calls);
const says = (page, id, part) => page.waitForFunction(([id, part]) => document.querySelector(id).textContent.includes(part), [id, part]);
const toast = (page, part) => page.locator("#app-toasts .cee-toast", { hasText: part }).first().waitFor();

test("Recordings: listen, record, and the file stands in the list with what it lacks", async () => {
  const page = await open();
  assert.equal(await page.locator("#cee-soon-recordings").count(), 0, "the entry to come is a page here");
  await says(page, "#cee-recordings-source", "bereit");
  assert.equal(await page.locator("#cee-recordings-empty").isVisible(), true);
  assert.equal(await page.locator("#cee-recordings-folder").isVisible(), false);
  assert.equal(await page.locator("#cee-recordings-level").isVisible(), false);
  await page.click("#cee-recordings-listen");
  await says(page, "#cee-recordings-listen", "Ton aus");
  await page.evaluate(() => { window.__sound.level = 0.5; });
  await page.waitForFunction(() => document.querySelector("#cee-recordings-level").getAttribute("aria-valuenow") === "90");
  await page.click("#cee-recordings-record");
  await says(page, "#cee-recordings-record", "Aufnahme beenden");
  const [, [, { name }]] = await calls(page);
  assert.match(name, /^Electribe \d{4}-\d\d-\d\d \d\d-\d\d-\d\d\.wav$/);
  await page.evaluate(() => { Object.assign(window.__sound, { length: 65_000, state: 2, faults: { gaps: 2, lostFrames: 480, pausedMs: 3000 } }); });
  await says(page, "#cee-recordings-source", "selbst");
  await says(page, "#cee-recordings-time", "Aufnahme: 1:05. Aussetzer: 2, zusammen 10 ms. Pause durch das Gerät: 0:03.");
  await page.click("#cee-recordings-record");
  await toast(page, `${name} ist gespeichert. Aussetzer: 2`);
  const row = page.locator("#cee-recordings-list .ui-row");
  assert.equal(await row.locator(".ui-row-title").textContent(), name.replace(".wav", ""));
  assert.deepEqual((await row.locator(".ui-row-meta").allTextContents()).slice(1), ["Aussetzer: 2, zusammen 10 ms.", "Pause durch das Gerät: 0:03."]);
  assert.equal(await page.locator("#cee-recordings-time").isVisible(), false);
  await page.click("#cee-recordings-listen");
  await says(page, "#cee-recordings-listen", "Hören");
  assert.deepEqual((await calls(page)).map(c => c[0]), ["sound_listen", "sound_record", "sound_record_stop", "sound_listen"]);
  assert.deepEqual(page.errors, []);
});

test("Recordings: play opens the file, the trash deletes at the second press", async () => {
  const page = await open({ files: [{ name: "Electribe 2026-12-26 15-04-05.wav", bytes: 192_044, length: 1000, changed: 1 }] });
  const button = n => page.locator("#cee-recordings-list button").nth(n);
  await button(0).click();
  await page.waitForFunction(() => window.__calls.length === 1);
  await button(1).click();
  assert.equal(await button(1).textContent(), "Wirklich löschen?");
  assert.deepEqual(await calls(page), [["recordings_open", { name: "Electribe 2026-12-26 15-04-05.wav" }]]);
  await button(1).click();
  await page.locator("#cee-recordings-empty").waitFor();
  assert.deepEqual((await calls(page)).at(-1), ["recordings_delete", { name: "Electribe 2026-12-26 15-04-05.wav" }]);
});

test("Recordings: says what is missing without an Electribe, with USB AUDIO off and after a pulled cable", async () => {
  const page = await open({ device: "none" });
  await says(page, "#cee-recordings-source", "USB-Kabel");
  assert.equal(await page.locator("#cee-recordings-listen").isDisabled(), true);
  await page.evaluate(() => { window.__sound.device = "off"; });
  await says(page, "#cee-recordings-source", "USB AUDIO");
  assert.equal(await page.locator("#cee-recordings-record").isDisabled(), true);
  await page.evaluate(() => { window.__sound.device = "ready"; });
  await page.click("#cee-recordings-record");
  await says(page, "#cee-recordings-record", "Aufnahme beenden");
  // The cable goes while another page is open: the message comes there as well.
  await page.click("#cee-tab-start");
  await page.evaluate(() => { window.__files = [{ name: window.__sound.recording, bytes: 192_044, length: 1000, changed: 1 }]; window.__sound.lost = true; });
  await toast(page, "nicht mehr da");
  await toast(page, "ist gespeichert");
  await page.click("#cee-tab-recordings");
  await page.locator("#cee-recordings-list .ui-row").waitFor();
  await says(page, "#cee-recordings-source", "USB-Kabel");
});

test("Recordings: Linux without the right shows the command", async () => {
  const page = await open({ fail: "usb.permission" });
  assert.equal(await page.locator("#cee-recordings-udev").isVisible(), false);
  await page.click("#cee-recordings-listen");
  await toast(page, "Terminal");
  assert.match(await page.locator("#cee-recordings-udev").textContent(), /0944.+uaccess/);
});

test("Recordings stays an entry to come where the app has no sound", async () => {
  const page = await h.page();
  await page.goto(`${h.url}#recordings`);
  assert.equal(await page.locator("#cee-soon-recordings").isDisabled(), true);
  assert.equal(await page.locator("#cee-tab-recordings, #cee-area-recordings").count(), 0);
  assert.equal(await page.locator("#cee-areas [aria-selected='true']").getAttribute("data-tab"), "start");
  assert.deepEqual(page.errors, []);
});
