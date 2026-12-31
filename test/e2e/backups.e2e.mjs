import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { setUp, connectReal } from "./harness.mjs";
import { makeFirmware } from "../helpers.mjs";
import { file } from "../support/sample-file.mjs";
import { PatternFile, BLOCK_SIZE } from "../../src/pattern.mjs";
import { parseSampleFile } from "../../src/sample-file.mjs";
import { unzipEntries } from "../../src/zip.mjs";

// The page Backups (site/app/backups.mjs) in Chrome: from the simulated device, from a card the desktop app finds, from picked files.
let h;
before(async () => { h = await setUp(); h.file("system.vsb", await makeFirmware()); });
after(async () => { await h.tearDown(); });

const pattern = name => {
  const b = new Uint8Array(BLOCK_SIZE);
  for (const [at, s] of [[0, "PTST"], [0x10, name], [15356, "PTED"]]) [...s].forEach((c, i) => { b[at + i] = c.charCodeAt(0); });
  return b;
};
const patternFile = blue => PatternFile.build(new Uint8Array(256), [pattern("One"), pattern("Two")], { blue }).toBytes();
const said = (page, part) => page.locator("#app-toasts .cee-toast", { hasText: part }).first().waitFor();
const saved = async page => {
  const download = await page.waitForEvent("download");
  assert.match(download.suggestedFilename(), /^GELUMPE-Backup-\d{4}(-\d\d){4}\.zip$/);
  const files = await unzipEntries(new Uint8Array(readFileSync(await download.path())), () => true);
  return Object.fromEntries(files.map(f => [f.name, f.bytes]));
};
const lines = page => page.locator(".cee-backups-line").allTextContents();
const notes = page => page.locator("#cee-backups-done .cee-note").allTextContents();

async function open({ query = "cardfiles", samples = file({ 500: "Kick", 501: "Snare" }) } = {}) {
  const page = await h.page({ device: true });
  await page.goto(`${h.url}?${query}#device`);
  await page.evaluate(() => window.__ceeStubReady);
  await page.evaluate(({ block, bytes }) => {
    window.__ceeSim.device.bank.set(249, Uint8Array.from(block));
    if (bytes) window.__ceeCard?.set("e2sSample.all", Uint8Array.from(bytes));
  }, { block: Array.from(pattern("Last")), bytes: samples && Array.from(samples) });
  await connectReal(page);
  await page.click("#cee-tab-backups");
  return page;
}

/** The desktop app's side of a card in the computer (src-tauri/src/blech_card.rs), its exports in `files`. */
const inApp = (page, volumes) => page.addInitScript(all => {
  window.__volumes = all;
  window.__TAURI__ = { core: { invoke: async (command, args) => {
    const card = window.__volumes.find(v => v.root === args?.root);
    if (command === "blech_cards") return window.__volumes.map(({ root, volume }) => ({ root, volume }));
    if (command === "blech_card_exports") return Object.keys(card.files);
    if (command === "blech_card_read") return Uint8Array.from(card.files[args.path]).buffer;
    throw new Error(command);
  } } };
}, volumes);

test("one press saves all patterns and the samples of the connected Electribe in one file", async () => {
  const page = await open();
  assert.equal(await page.locator("#cee-backups-zone").isVisible(), false);
  const got = saved(page);
  await page.click("#cee-backups-go");
  const files = await got;
  assert.deepEqual(Object.keys(files), ["electribe_sampler_allpattern.e2sallpat", "e2sSample.all"]);
  const patterns = PatternFile.parse(files["electribe_sampler_allpattern.e2sallpat"]);
  assert.deepEqual([patterns.count, patterns.name(250)], [250, "Last"]);
  assert.deepEqual(parseSampleFile(files["e2sSample.all"]).samples.map(s => s.name), ["Kick", "Snare"]);
  await page.locator("#cee-backups-done").waitFor();
  assert.match((await lines(page)).join("|"), /^Patterns: 250\|Samples: 2, /);
  assert.deepEqual(await notes(page), []);
  assert.match(await page.locator("#cee-backups-where").textContent(), /GELUMPE-Backup-.*im Ordner Downloads/);
  assert.equal(await page.locator("#cee-backups-job").isVisible(), false);
  assert.deepEqual(page.errors, []);
});

test("while a pattern plays the page says to press STOP and goes on by itself", async () => {
  const page = await open();
  await page.evaluate(() => { window.__ceeSim.device.playing = true; });
  await page.click("#cee-backups-go");
  await page.locator("#cee-backups-stop", { hasText: "Drück STOP" }).waitFor();
  const got = saved(page);
  await page.evaluate(() => { window.__ceeSim.device.playing = false; });
  await page.locator("#cee-backups-stop").waitFor({ state: "hidden" });
  assert.equal(Object.keys(await got).length, 2);
});

test("a stopped backup saves nothing and the page is ready for the next", async () => {
  const page = await open({ query: "cardfiles&latency=30" });
  await page.click("#cee-backups-go");
  await page.click("#cee-backups-cancel");
  await page.locator("#cee-backups-cancel").waitFor({ state: "hidden" });
  assert.equal(await page.locator("#cee-backups-done").isVisible(), false);
  assert.equal(await page.locator("#cee-backups-go").isEnabled(), true);
});

test("a pulled cable says so, and the page offers the files instead", async () => {
  const page = await open({ query: "cardfiles&latency=30" });
  await page.click("#cee-backups-go");
  await page.locator("#cee-backups-job").waitFor();
  await page.evaluate(() => { const out = window.__ceeSim.access.outputs.get("sim-out"); out.state = "disconnected"; window.__ceeSim.access.onstatechange?.({ port: out }); });
  await said(page, "Das Backup hat nicht geklappt");
  await page.locator("#cee-backups-zone").waitFor();
  assert.equal(await page.locator("#cee-backups-done").isVisible(), false);
});

test("a blue Electribe without own samples gives its patterns and a sentence about the samples", async () => {
  const page = await open({ query: "cardfiles&blue", samples: null });
  const got = saved(page);
  await page.click("#cee-backups-go");
  const files = await got;
  assert.deepEqual(Object.keys(files), ["electribe_allpattern.e2allpat"]);
  assert.equal(PatternFile.parse(files["electribe_allpattern.e2allpat"], { blue: true }).count, 250);
  await page.locator("#cee-backups-done").waitFor();
  assert.match((await notes(page)).join(), /liegt keine Sample-Datei/);
});

test("on a phone the card is chosen once, then the page offers its backup", async () => {
  const page = await h.page();
  await inApp(page, []);
  await page.addInitScript(() => {
    window.__GELUMPE_MOBILE = { version: "0.0.0", platform: "android" };
    const { invoke } = window.__TAURI__.core;
    const card = { root: "content://card", volume: "SD card", files: {} };
    window.__TAURI__.core.invoke = async (command, args) => {
      if (command !== "card_add") return invoke(command, args);
      window.__volumes = [card];
      return { card, korg: true };
    };
  });
  await page.goto(`${h.url}#backups`);
  await page.click("#cee-backups-card");
  await page.getByRole("dialog").getByRole("button", { name: "SD-Karte wählen" }).click();
  await page.locator("#cee-backups-source", { hasText: "SD-Karte im Handy: SD card" }).waitFor();
  await page.locator("#cee-backups-go").waitFor();
  assert.equal(await page.locator("#cee-backups-card").count(), 0);
});

test("without a device the desktop app takes the card in the computer, the newest exports of it", async () => {
  const page = await h.page();
  await inApp(page, [{ root: "/Volumes/E2", volume: "E2", files: {
    "KORG/blechtribe/old.e2sallpat": [1], "KORG/blechtribe/Patterns/electribe_sampler_allpattern.e2sallpat": Array.from(patternFile(false)), "KORG/blechtribe/Sample/e2sSample.all": Array.from(file({ 500: "Kick" })),
  } }]);
  await page.goto(`${h.url}#backups`);
  await page.locator("#cee-backups-source", { hasText: "SD-Karte im Rechner: E2" }).waitFor();
  assert.equal(await page.locator("#cee-backups-zone").isVisible(), false);
  const got = saved(page);
  await page.click("#cee-backups-go");
  assert.deepEqual(Object.keys(await got), ["electribe_sampler_allpattern.e2sallpat", "e2sSample.all"]);
  await page.locator("#cee-backups-done").waitFor();

  await page.evaluate(() => { window.__volumes = [{ root: "/Volumes/A", volume: "A", files: {} }, { root: "/Volumes/B", volume: "B", files: {} }]; });
  await page.locator("#cee-backups-go-2", { hasText: "Backup von B" }).waitFor();
  await page.click("#cee-backups-go-2");
  await said(page, "Auf der Karte B liegen noch keine Patterns");
  await page.evaluate(() => { window.__volumes = []; });
  await page.locator("#cee-backups-zone").waitFor();
});

test("without a device and a card the picked files are checked and saved", async () => {
  const page = await h.page();
  await page.goto(`${h.url}#backups`);
  const pick = (...files) => page.setInputFiles("#cee-backups-file", files.map(([name, bytes]) => ({ name, mimeType: "application/octet-stream", buffer: Buffer.from(bytes) })));
  await page.locator("#cee-backups-zone").waitFor();
  assert.equal(await page.locator("#cee-backups-start").isVisible(), false);
  await pick(["e2sSample.all", new Uint8Array(400)]);
  await said(page, "e2sSample.all ist keine Pattern-Datei");
  const got = saved(page);
  await pick(["electribe_allpattern.e2allpat", patternFile(true)]);
  assert.deepEqual(Object.keys(await got), ["electribe_allpattern.e2allpat"]);
  await page.locator("#cee-backups-done").waitFor();
  assert.deepEqual(await lines(page), ["Patterns: 2"]);
  assert.match((await notes(page)).join(), /Samples sind nicht dabei/);
  assert.deepEqual(page.errors, []);
});

test("on Android a backup whose save dialog was called off is kept for another try", async () => {
  const page = await h.page();
  await page.addInitScript(() => {
    window.__GELUMPE_MOBILE = { version: "1.5.0", platform: "android" };
    window.__saves = [];
    window.__TAURI__ = { core: { invoke: async (command, body, options) => {
      if (command !== "file_save") throw new Error(command);
      window.__saves.push(decodeURIComponent(options.headers["x-file-name"]));
      return window.__saves.length > 1;
    } } };
  });
  await page.goto(`${h.url}#backups`);
  await page.setInputFiles("#cee-backups-file", { name: "a.e2sallpat", mimeType: "application/octet-stream", buffer: Buffer.from(patternFile(false)) });
  await page.locator("#cee-backups-done", { hasText: "Backup noch nicht gespeichert" }).waitFor();
  await page.click("#cee-backups-save");
  await page.locator("#cee-backups-done", { hasText: "Backup gespeichert" }).waitFor();
  assert.equal(await page.locator("#cee-backups-save").count(), 0);
  const saves = await page.evaluate(() => window.__saves);
  assert.equal(saves[0], saves[1]);
});
