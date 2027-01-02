import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { setUp, go, sdMenu } from "./harness.mjs";
import { makeFirmware } from "../helpers.mjs";

/** `seconds` of silence as the app writes a recording: 48 kHz, 16 bit, stereo. */
function wav(seconds) {
  const data = seconds * 192_000, out = Buffer.alloc(44 + data);
  out.write("RIFF"); out.writeUInt32LE(36 + data, 4); out.write("WAVEfmt ", 8); out.writeUInt32LE(16, 16);
  out.writeUInt16LE(1, 20); out.writeUInt16LE(2, 22); out.writeUInt32LE(48_000, 24); out.writeUInt32LE(192_000, 28);
  out.writeUInt16LE(4, 32); out.writeUInt16LE(16, 34); out.write("data", 36); out.writeUInt32LE(data, 40);
  return out;
}

// The page Recordings (site/app/recordings.mjs, usb-sound.mjs) in Chrome, with the desktop app's sound (src-tauri/src/sound.rs) played by the test.
let h;
before(async () => { h = await setUp(); h.file("system.vsb", await makeFirmware()); });
after(async () => { await h.tearDown(); });

const quiet = { listening: false, recording: null, length: 0, level: 0, state: null, faults: { gaps: 0, lostFrames: 0, pausedMs: 0 }, lost: false, error: null };

async function open({ device = "ready", files = [], fail = null, plugged = false, phone = false } = {}) {
  const page = await h.page(plugged ? { device: true } : {});
  if (phone) await page.setViewportSize({ width: 360, height: 740 });
  await page.addInitScript(({ quiet, device, files, fail, phone }) => {
    if (phone) window.__GELUMPE_MOBILE = { platform: "android", usbSound: true };
    else window.__GELUMPE_APP = { usbSound: true };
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
      if (command === "recordings_read" && phone) {
        window.__calls.push([command, args]);
        return Uint8Array.from(atob(window.__wav), c => c.charCodeAt(0)).slice(args.from, args.from + 200_000).buffer;
      }
      if (command === "recordings_read") return Uint8Array.from(atob(window.__wav), c => c.charCodeAt(0)).buffer;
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
      if (command === "recordings_save") return true;
      if (command === "recordings_delete") window.__files = window.__files.filter(f => f.name !== args.name);
      return null;
    } } };
  }, { quiet, device, files, fail, phone });
  await page.goto(phone ? `${h.url}#recordings` : h.url);
  if (phone) await page.locator("#cee-recordings-listen").waitFor();
  else if (plugged) await go(page, "device");
  else await page.click("#cee-tab-recordings");
  return page;
}
const inMenu = page => page.locator("#cee-usb-listen");
const calls = page => page.evaluate(() => window.__calls);
const says = (page, id, part) => page.waitForFunction(([id, part]) => document.querySelector(id).textContent.includes(part), [id, part]);
const toast = (page, part) => page.locator("#app-toasts .cee-toast", { hasText: part }).first().waitFor();

test("Recordings: listen, record, and the file stands in the list with what it lacks", async () => {
  const page = await open();
  assert.equal(await page.locator("#cee-soon-recordings").count(), 0, "the entry to come is a page here");
  await page.waitForFunction(() => !document.querySelector("#cee-recordings-listen").disabled);
  assert.equal(await page.locator("#cee-recordings-source").isVisible(), false, "nothing to do, nothing to read");
  assert.equal(await page.locator("#cee-rec-kept").isVisible(), false);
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
  await says(page, "#cee-recordings-title", "Aufnahme: 1:05");
  await says(page, "#cee-recordings-faults", "Aussetzer: 2, zusammen 10 ms. Pause durch das Gerät: 0:03.");
  await page.click("#cee-recordings-record");
  await toast(page, `${name} ist gespeichert. Aussetzer: 2`);
  const card = page.locator("[data-take]");
  assert.equal(await card.locator("h3").textContent(), name.replace(".wav", ""));
  assert.deepEqual((await card.locator("p").allTextContents()), ["1:05 min, 11,9 MB", "Aussetzer: 2, zusammen 10 ms. Pause durch das Gerät: 0:03."]);
  assert.equal(await page.locator("#cee-recordings-title").textContent(), "Ton über USB");
  await page.click("#cee-recordings-listen");
  await says(page, "#cee-recordings-listen", "Hören");
  assert.deepEqual((await calls(page)).map(c => c[0]), ["sound_listen", "sound_record", "sound_record_stop", "sound_listen"]);
  assert.deepEqual(page.errors, []);
});

test("Recordings: a take plays in its card and goes with a second click, a long one opens in the computer's program", async () => {
  const [short, long] = ["Electribe 2026-12-26 15-04-05.wav", "Electribe 2026-12-26 14-00-00.wav"];
  const page = await open({ files: [{ name: short, bytes: 384_044, length: 2000, changed: 2 }, { name: long, bytes: 691_200_044, length: 3_600_000, changed: 1 }] });
  await page.evaluate(b64 => { window.__wav = b64; }, wav(2).toString("base64"));
  await page.click(`[data-take="${long}"] [data-action="play"]`);
  await page.waitForFunction(() => window.__calls.length === 1);
  assert.equal(await page.locator("audio").count(), 0);
  await page.click(`[data-take="${short}"] [data-action="play"]`);
  await page.waitForFunction(() => document.querySelector("[data-take] audio")?.readyState > 0);
  assert.equal(Math.round(await page.locator(`[data-take="${short}"] audio`).evaluate(a => a.duration)), 2);
  await page.evaluate(() => { const player = document.querySelector("audio"); player.loop = true; return player.play(); });
  await page.click(`[data-take="${long}"] [data-action="play"]`);
  await page.waitForFunction(() => window.__calls.length === 2);
  assert.equal(await page.locator("audio").evaluate(a => a.paused), false, "drawing the list anew leaves the player running");
  const trash = page.locator(`[data-take="${short}"] [data-action="trash"]`);
  await trash.click();
  assert.equal(await trash.getAttribute("aria-label"), `${short} wirklich löschen`);
  await page.keyboard.press("Escape");
  await trash.click();
  assert.equal(await page.locator("[data-take]").count(), 2, "Escape takes the first click back");
  await trash.click();
  await page.locator(`[data-take="${short}"]`).waitFor({ state: "detached" });
  await page.waitForFunction(long => document.activeElement.closest("[data-take]")?.dataset.take === long, long);
  await page.click("#cee-rec-folder");
  await page.waitForFunction(() => window.__calls.length === 4);
  assert.deepEqual(await calls(page), [["recordings_open", { name: long }], ["recordings_open", { name: long }], ["recordings_delete", { name: short }], ["recordings_open", { name: null }]]);
  assert.deepEqual(page.errors, []);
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
  await page.locator("[data-take]").waitFor();
  await says(page, "#cee-recordings-source", "USB-Kabel");
});

test("Recordings: Linux without the right shows the command", async () => {
  const page = await open({ fail: "usb-permission" });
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

test("Emulator: with the real device the menu has the sound over USB, one state with Hören on the page Recordings", async () => {
  const page = await open({ plugged: true });
  await sdMenu(page);
  await page.locator(".cee-emu-row", { has: inMenu(page) }).click();
  await says(page, "#cee-recordings-listen", "Ton aus");
  assert.equal(await inMenu(page).isChecked(), true);
  assert.deepEqual(await calls(page), [["sound_listen", { on: true }]]);
  await page.click("#cee-tab-recordings");
  await page.click("#cee-recordings-listen");
  await says(page, "#cee-recordings-listen", "Hören");
  await go(page, "device");
  await sdMenu(page);
  assert.equal(await inMenu(page).isChecked(), false);
  await page.locator(".cee-emu-row", { has: inMenu(page) }).click();
  await page.waitForFunction(() => window.__sound.listening);
  await page.evaluate(() => { window.__sound.recording = "Take.wav"; });
  await go(page, "emu");
  await page.waitForFunction(() => !window.__sound.listening);
  assert.equal((await calls(page)).some(([command]) => command === "sound_record_stop"), false, "a recording goes on");
  await sdMenu(page);
  assert.equal(await inMenu(page).isDisabled(), true, "the emulated device has no USB sound");
  assert.equal(await inMenu(page).isChecked(), false);
  assert.deepEqual(page.errors, []);
});

test("Emulator: the Volume knob of the drawing turns how loud the sound over USB plays, also after a reload", async () => {
  const page = await open({ plugged: true });
  const knob = page.locator("#cee-e2-volume");
  assert.equal(await knob.getAttribute("aria-valuenow"), "127");
  assert.deepEqual(await calls(page), [], "full is what the app starts with");
  await knob.focus();
  await page.keyboard.press("Home");
  for (let n = 0; n < 6; n++) await page.keyboard.press("PageUp");
  const [command, { volume }] = (await calls(page)).at(-1);
  assert.equal(command, "sound_volume");
  assert.ok(Math.abs(volume - (60 / 127) ** 2) < 1e-9);
  await page.reload();
  await go(page, "device");
  assert.equal(await knob.getAttribute("aria-valuenow"), "60");
  assert.deepEqual(await calls(page), [["sound_volume", { volume }]]);
  assert.deepEqual(page.errors, []);
});

test("Emulator: with USB AUDIO off the sound's switch springs back and says what to set, on Linux it opens the page with the command", async () => {
  const off = await open({ plugged: true, device: "off", fail: "usb-off" });
  await sdMenu(off);
  await off.locator(".cee-emu-row", { has: inMenu(off) }).click();
  await toast(off, "USB AUDIO auf ON");
  assert.deepEqual(await calls(off), [["sound_listen", { on: true }]]);
  assert.equal(await inMenu(off).isChecked(), false);
  const linux = await open({ plugged: true, fail: "usb-permission" });
  await sdMenu(linux);
  await linux.locator(".cee-emu-row", { has: inMenu(linux) }).click();
  await linux.locator("#cee-recordings-udev").waitFor();
});

test("Recordings on a phone: says so when Android's question was declined, plays a take from its pieces and saves a copy", async () => {
  const name = "Electribe 2026-12-26 15-04-05.wav";
  const page = await open({ phone: true, fail: "usb-denied", files: [{ name, bytes: 384_044, length: 2000, changed: 2 }] });
  await page.click("#cee-recordings-listen");
  await toast(page, "Android");
  assert.equal(await page.locator("#cee-recordings-udev").isVisible(), false);
  assert.equal(await page.locator("#cee-rec-folder").count(), 0, "the recordings lie in the app's own files");
  await page.evaluate(b64 => { window.__wav = b64; window.__calls = []; }, wav(2).toString("base64"));
  await page.click('[data-action="play"]');
  await page.waitForFunction(() => document.querySelector("[data-take] audio")?.readyState > 0);
  assert.equal(Math.round(await page.locator("[data-take] audio").evaluate(a => a.duration)), 2);
  assert.deepEqual((await calls(page)).map(([, { from }]) => from), [0, 200_000, 384_044]);
  await page.click('[data-action="save"]');
  await toast(page, "gespeichert");
  assert.deepEqual((await calls(page)).at(-1), ["recordings_save", { name }]);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, "nothing stands out at 360 px");
  assert.deepEqual(page.errors, []);
});
