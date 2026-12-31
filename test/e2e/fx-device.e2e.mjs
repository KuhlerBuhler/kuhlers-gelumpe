import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { setUp, go, connectReal } from "./harness.mjs";
import { fakeService, TOKEN } from "./support/fake-emu.mjs";
import { makeFirmwareWithArrays, makeRecord } from "../helpers.mjs";
import { readUnits } from "../../src/node.mjs";
import { readFx, fxText } from "../../src/fx-v2.mjs";
import { collectionFor, parseCollection } from "../../src/fx-collection.mjs";
import { FX_CATALOG } from "../../data/fx/catalog.mjs";
import { presetRoom } from "../../src/presets.mjs";

// The export of e2sFx.all reads the effects from the connected Electribe (src/device-fx.mjs): its build, the names of
// its presets, and the e2sFx.all on its card, all over BLECH's reads. Here the device is the simulated one with a card.
let h;
let fake;
let vsb;
const units = readUnits();
const catalog = FX_CATALOG.find(x => x.kind === "ifx");
before(async () => {
  h = await setUp();
  fake = await fakeService(new URL(h.url).origin, { sdDir: h.dir });
  vsb = await makeFirmwareWithArrays([
    { kind: "mfx", slot: 1, record: makeRecord("mfx", { name: "Mod Delay", devices: { mfx: 0x3b } }) },
    { kind: "ifx", slot: 1, record: makeRecord("ifx", { name: "Chorus", devices: { ifx1: 0x11 } }) },
  ], { patched: true });
  h.file("system.vsb", vsb);
});
after(async () => {
  fake.server.closeAllConnections?.();
  fake.server.close();
  await h.tearDown();
});

test("Vom Gerät lesen is not there without a device", async () => {
  const page = await h.page();
  await page.goto(`${h.url}#baukasten`);
  await page.click("#cee-baukasten-page-export");
  assert.equal(await page.locator("#cee-bk-device-read").isHidden(), true);
  assert.equal(await page.locator("#cee-bk-device-read-help").isHidden(), true);
  assert.equal(await page.locator("#cee-bk-collection-write").isHidden(), true, "no write to the device without one");
  assert.deepEqual(page.errors, []);
});

test("Vom Gerät lesen: the device's build and preset names, e2sFx.all from its card on the places, the export from the device", async () => {
  const card = collectionFor("hacktribe", vsb, [{ kind: "ifx", slot: 5, preset: readFx(fxText(catalog), units).preset }], units);
  assert.equal(card.ok, true, card.reason);
  const page = await h.page({ device: true });
  await page.goto(`${h.url}?card#device`);
  await page.evaluate(() => window.__ceeStubReady);
  await page.evaluate(b => { window.__ceeCard.set("e2sFx.all", Uint8Array.from(b)); window.__ceeCard.set("e2sSample.all", new Uint8Array(4096)); }, Array.from(card.bytes));
  await connectReal(page);
  await page.click("#cee-tab-baukasten");
  await page.click("#cee-baukasten-page-export");
  await page.locator("#cee-bk-device-read:not([disabled])").waitFor();
  await page.click("#cee-bk-device-read");
  await page.locator("#app-toasts .cee-toast", { hasText: "Vom Gerät gelesen" }).waitFor();
  assert.match(await page.locator("#cee-bk-device-read-help").textContent(), /e2sFx\.all von der Karte: 1 Einträge/);
  assert.equal(await page.inputValue("#cee-bk-firmware"), "hacktribe", "the device's build is the one named");
  assert.equal(await page.locator("#cee-bk-slots-ifx li[data-slot='5'] .ui-row-title").textContent(), catalog.name, "the card's entry is on its place");
  await page.click("#cee-bk-export-tab-mfx");
  await page.click("#cee-bk-add");
  assert.equal(await page.locator("#cee-bk-picker-place option[value='1']").textContent(), "1 · Mod Delay", "the device's names");
  await page.selectOption("#cee-bk-picker-place", "2");
  await page.locator("#cee-bk-picker-list [data-id='factory:1']").click();
  await page.locator("#cee-bk-picker").getByRole("button", { name: "Fertig" }).click();
  // No firmware file and no download of Korg's: the records come from the device.
  const bytes = await h.download(page, () => page.click("#cee-bk-collection"));
  const read = parseCollection(bytes);
  assert.equal(read.ok, true, read.reason);
  assert.equal(read.build, "hacktribe");
  assert.equal(readFx(read.entries.find(e => e.kind === "mfx" && e.index === 1).text, units).preset.name, "Mod Delay", "a factory preset moved, read from the device");
  assert.ok(read.entries.some(e => e.kind === "ifx" && e.index === 4), "the card's entry goes back out");
  // The firmware says it writes e2sFx.all (INFO flag): the same file goes onto the card over the cable after a question.
  await page.locator("#cee-bk-collection-write:not([disabled])").click();
  await page.locator("dialog.ui-dialog[open]").getByRole("button", { name: "Aufs Gerät schreiben" }).click();
  await page.locator("#app-toasts .cee-toast", { hasText: "liegt auf der Karte" }).waitFor();
  assert.deepEqual(new Uint8Array(await page.evaluate(() => Array.from(window.__ceeCard.get("e2sFx.all")))), bytes);
  assert.deepEqual(page.errors, []);
});

test("Aufs Gerät: a firmware that makes room (FX SLOT) offers the free places past the menu up to 100, and an effect loads onto one", async () => {
  const hall = FX_CATALOG.find(x => x.kind === "mfx");
  const firmware = await makeFirmwareWithArrays([
    { kind: "mfx", slot: 1, record: makeRecord("mfx", { name: "Hall", devices: { mfx: hall.stages[0].unit } }) },
    { kind: "ifx", slot: 1, record: makeRecord("ifx", { name: "Chorus", devices: { ifx1: 0x11 } }) },
  ], { patched: true });
  const count = presetRoom(firmware, "mfx").count;
  h.file("system.vsb", firmware);
  try {
    const page = await h.page({ device: true });
    await page.goto(`${h.url}?card#emu=${fake.port}:${TOKEN}`);
    await page.evaluate(() => window.__ceeStubReady);
    await page.setInputFiles("#cee-emu-vsb", h.file("system.vsb", firmware));
    await page.locator("#cee-emu-vsb ~ .ui-dropzone-files", { hasText: "erkannt" }).waitFor();
    await page.locator("#cee-fx-slot option").first().waitFor({ state: "attached" });   // the effects panel has read the file
    // A change goes through the emulator first: it runs behind the connected device.
    await page.click("#cee-e2-power");
    await page.locator("#cee-emu-status", { hasText: "läuft" }).waitFor();
    await connectReal(page);
    await page.locator("#cee-rehearse-state", { hasText: "Probe im Emulator: an" }).waitFor({ state: "attached", timeout: 15_000 });
    await go(page, "mfx-presets");
    await page.locator("#cee-bk-mfx-catalog li", { hasText: hall.name }).locator(".ui-card-link").click();
    await page.click("#cee-bk-detail-load");
    const units = page.locator("dialog[open] .cee-bk-unit");
    await units.first().waitFor();
    assert.equal(await page.locator("dialog[open] .cee-bk-unit", { hasText: "Hall" }).count(), 1, "the preset of the menu");
    const free = page.locator("dialog[open] .cee-bk-unit", { hasText: "frei" });
    assert.equal(await free.count(), 100 - count, "every place past the menu up to 100 is free");
    assert.equal(await free.first().locator("strong").textContent(), String(count + 1));
    assert.equal(await free.last().locator("strong").textContent(), "100");
    await free.first().click();
    // 30 fields of the catalog effect have no known effect on the sound: the gate asks before sending
    await page.locator("dialog.ui-dialog[open]").getByRole("button", { name: "Senden" }).click();
    await page.locator("#app-toasts .cee-toast", { hasText: `liegt jetzt auf Master-Effekt ${count + 1}` }).waitFor();
    // The device was asked first and grew its menu to the place; the record went there afterwards.
    const after = await page.evaluate(async () => {
      const { menuLength, recordOf, nameAt } = await import("/src/presets.mjs");
      const bytes = window.__ceeSim.device.image.bytes;
      return { length: menuLength(bytes, "mfx").value, name: nameAt(bytes, recordOf(bytes, "mfx", menuLength(bytes, "mfx").value).file).trim() };
    });
    assert.deepEqual(after, { length: count + 1, name: hall.name });
    assert.deepEqual(page.errors, []);
  } finally {
    h.file("system.vsb", vsb);
  }
});
