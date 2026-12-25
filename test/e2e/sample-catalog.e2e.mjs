import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { connectReal, setUp } from "./harness.mjs";
import { fakeService, TOKEN } from "./support/fake-emu.mjs";
import { severeViolations } from "./support/axe.mjs";
import { makeFirmware, makePatternFile } from "../helpers.mjs";
import { esxFile } from "../support/esx-file.mjs";
import { wav } from "../support/sample-file.mjs";
import { drumTrack, RATE } from "../loop-audio.mjs";
import { toWav16 } from "../../src/loop-cut.mjs";
import { SAMPLE_FILE } from "../../src/device.mjs";
import { Pattern } from "../../src/pattern.mjs";
import { PATTERN_FILE } from "../../src/map/address.mjs";
import { NO_SAMPLE, PARTS } from "../../src/pattern-set.mjs";
import { applyPlan, editEntry, emptySampleFile, entryFromWav, parseSampleFile, planChange, recordFields } from "../../src/sample-file.mjs";

let h;
before(async () => { h = await setUp(); h.file("system.vsb", await makeFirmware()); });
after(async () => { await h.tearDown(); });

/** A sample file of [slot, name, frames, fields]; another length is another audio. */
const fileOf = rows => {
  const empty = emptySampleFile();
  return applyPlan(empty, planChange(empty, parseSampleFile(empty), { add: rows.map(([slot, name, frames, fields = {}]) => ({ slot, bytes: editEntry(entryFromWav(wav({ frames }), slot, name), fields) })) }));
};
const samples = bytes => parseSampleFile(Uint8Array.from(bytes)).samples.map(s => [s.slot, s.name]);
/** A pattern file whose first patterns play these zero-based slots on their first parts. */
function patternsWith(...patterns) {
  const file = makePatternFile();
  const block = (file.length - PATTERN_FILE.header) / 250;
  for (let n = 0; n < 250; n++) for (let part = 0; part < PARTS; part++) {
    const slot = patterns[n]?.[part] ?? NO_SAMPLE;
    file.set([slot & 255, slot >> 8], PATTERN_FILE.header + n * block + Pattern.offset("part.sample", [part]));
  }
  return file;
}
const toast = (page, hasText) => page.locator("#app-toasts .cee-toast", { hasText }).waitFor();
const rows = page => page.locator("#cee-cat-list tbody .cee-sf-row");
const names = page => page.locator("#cee-cat-list .cee-sf-name input").evaluateAll(list => list.map(i => i.value));
async function catalog(query = "", options) {
  const page = await h.page(options);
  await page.goto(`${h.url}${query}#sample-catalog`);
  await page.locator("#cee-cat-add").waitFor();
  return page;
}
async function add(page, ...files) {
  await page.click("#cee-cat-add");
  await page.setInputFiles("#cee-add-files", files.map(([name, bytes]) => h.file(name, bytes)));
}
const built = page => page.locator("#cee-build-list tbody tr").evaluateAll(list => list.map(tr => [Number(tr.querySelector(".cee-sf-nr input")?.value ?? tr.querySelector(".cee-sf-nr").textContent), tr.querySelector(".cee-cat-name")?.textContent ?? null]));

test("a sample file with hundreds of samples goes into the catalogue and comes out byte for byte", async () => {
  const page = await catalog();
  const all = fileOf(Array.from({ length: 300 }, (_, i) => [500 + i + (i > 40 ? 7 : 0), `Kit ${i}`, 60 + i, { category: 2 + i % 16, tune: i % 24 - 12, oneShot: i % 3 > 0 }]));
  await add(page, ["Live.all", all]);
  await toast(page, "Neu im Katalog: 300.");
  assert.equal(await rows(page).count(), 100, "the list shows a part");
  assert.deepEqual(await severeViolations(page), []);
  await page.click("#cee-cat-build");
  await page.locator("#cee-build-count", { hasText: "300 Samples" }).waitFor();
  assert.deepEqual(await severeViolations(page), []);
  await page.click("#cee-build-save");
  const saved = await h.download(page, () => page.click('#cee-build-to [data-way="file"]'));
  assert.ok(Buffer.from(saved).equals(all), "the saved file is the one that came in");
  await page.click("#cee-build-back");
  await add(page, ["Live.all", all]);
  await toast(page, "Schon im Katalog: 300.");
  assert.deepEqual(page.errors, []);
});

test("a broken sample is named, the others go in", async () => {
  const page = await catalog();
  const all = fileOf([[500, "Good", 100], [501, "Cut", 200]]);
  await add(page, ["Alt.all", all.subarray(0, all.length - 50)], ["Kick.wav", wav({ frames: 70 })]);
  await page.locator("#cee-add-broken li", { hasText: "502" }).waitFor();
  await page.getByRole("dialog").locator("footer").getByRole("button", { name: "Schließen" }).click();
  assert.deepEqual((await names(page)).sort(), ["Good", "Kick"]);
  assert.deepEqual(page.errors, []);
});

test("sounds are found by name, tempo and origin, named, sorted into a category and deleted", async () => {
  const page = await catalog();
  await add(page, ["Live.all", fileOf([[500, "Kick", 100], [501, "Snare", 120]])], ["Beat.wav", toWav16(drumTrack(125, 8, 1), RATE)]);
  await toast(page, "Neu im Katalog: 3.");
  await page.fill("#cee-cat-search", "125 bpm");
  assert.deepEqual(await names(page), ["Beat"]);
  await page.fill("#cee-cat-search", "");
  await page.selectOption("#cee-cat-origin", { index: 1 });
  assert.deepEqual((await names(page)).sort(), ["Kick", "Snare"]);
  await page.selectOption("#cee-cat-origin", "");
  const kick = page.getByRole("textbox", { name: "Name, Kick" });
  await kick.fill("Bumm");
  await kick.press("Enter");
  await page.getByRole("combobox", { name: "Kategorie, Bumm" }).selectOption({ label: "Tom" });
  await page.selectOption("#cee-cat-category", { label: "Tom" });
  assert.deepEqual(await names(page), ["Bumm"]);
  await page.reload();
  await page.getByRole("checkbox", { name: "Bumm auswählen" }).check();
  await page.locator("#cee-cat-batch").getByRole("button", { name: "Löschen" }).click();
  await page.getByRole("dialog", { name: "Bumm löschen?" }).getByRole("button", { name: "Löschen" }).click();
  await page.waitForFunction(() => document.querySelectorAll("#cee-cat-list .cee-sf-row").length === 2);
  assert.deepEqual(page.errors, []);
});

test("a sound edited in the editor goes back over the old one and keeps its slot", async () => {
  const page = await catalog();
  await add(page, ["Live.all", fileOf([[640, "Tone", 48000, { category: 5 }]])]);
  await page.getByRole("button", { name: "Mehr zu Tone" }).click();
  await page.getByRole("menuitem", { name: "Im Editor öffnen" }).click();
  await page.locator("#cee-edit-result").waitFor();
  await page.click("#cee-edit-more");
  await page.getByRole("menuitem", { name: "Umdrehen" }).click();
  await page.click("#cee-edit-save");
  await page.click('#cee-save [data-way="replace"]');
  await toast(page, "Tone ist im Katalog.");
  await page.click("#cee-tab-sample-catalog");
  assert.equal(await rows(page).count(), 1);
  await page.click("#cee-cat-build");
  assert.deepEqual(await built(page), [[641, "Tone"]]);
  await page.click("#cee-build-save");
  const [sample] = parseSampleFile(await h.download(page, () => page.click('#cee-build-to [data-way="file"]'))).samples;
  assert.deepEqual([sample.slot, sample.name, sample.record.bytes[18]], [640, "Tone", 5]);
  assert.deepEqual(page.errors, []);
});

test("samples the patterns play keep their numbers; what is missing comes from the Electribe, only the unknown audio", async () => {
  const page = await catalog("?card", { device: true });
  await page.evaluate(() => window.__ceeStubReady);
  const device = fileOf([[500, "Kick", 100], [505, "Lost", 200], [600, "Unused", 300]]);
  await page.evaluate(([n, b]) => window.__ceeCard.set(n, Uint8Array.from(b)), [SAMPLE_FILE, Array.from(device)]);
  await connectReal(page);
  await page.click("#cee-tab-sample-catalog");
  await add(page, ["Alt.all", fileOf([[500, "Kick", 100], [501, "Hat", 150]])], ["Neu.wav", wav({ frames: 90 })]);
  await toast(page, "Neu im Katalog: 3.");
  await page.click("#cee-cat-build");
  await page.setInputFiles("#cee-build-pattern-file", h.file("Set.e2sallpat", patternsWith([500, 505], [505])));
  await page.locator("#cee-build-notes", { hasText: "leer sind: 1" }).waitFor();
  assert.deepEqual(await built(page), [[501, "Kick"], [502, "Hat"], [503, "Neu"], [506, null]]);
  await page.click("#cee-build-fill");
  await page.click('#cee-add [data-way="device"]');
  await toast(page, "Neu im Katalog: 1.");
  await page.waitForFunction(() => !document.querySelector("#cee-build-notes").textContent);
  assert.deepEqual(await built(page), [[501, "Kick"], [502, "Hat"], [503, "Neu"], [506, "Lost"]]);
  assert.deepEqual(page.errors, []);
});

test("a new sample file replaces the one on the emulator's card after a question; a slot is changed by hand", async t => {
  const fake = await fakeService(new URL(h.url).origin);
  t.after(() => fake.server.close());
  fake.card.own["KORG/blechtribe/Sample/e2sSample.all"] = Buffer.from(fileOf([[700, "Old", 80]]));
  const page = await h.page();
  await page.goto(`${h.url}#emu=${fake.port}:${TOKEN}`);
  fake.broadcast("status", { state: "running", booted: true, device_ms: 5000, speed: 1 });
  await page.click("#cee-tab-sample-catalog");
  await add(page, ["Live.all", fileOf([[500, "Kick", 100], [501, "Snare", 120]])]);
  await toast(page, "Neu im Katalog: 2.");
  await page.click("#cee-cat-build");
  const nr = page.getByRole("spinbutton", { name: "Platz, Kick" });
  await nr.fill("900");
  await nr.press("Enter");
  assert.deepEqual(await built(page), [[502, "Snare"], [900, "Kick"]]);
  await page.click("#cee-build-save");
  await page.click('#cee-build-to [data-way="emulator"]');
  const ask = page.getByRole("dialog", { name: "Emulator: alle Samples ersetzen?" });
  await ask.waitFor();
  assert.deepEqual(samples(fake.card.own["KORG/blechtribe/Sample/e2sSample.all"]), [[700, "Old"]], "nothing is written before the answer");
  await ask.getByRole("button", { name: "Alle ersetzen" }).click();
  await page.getByRole("dialog", { name: "Emulator neu starten?" }).waitFor();
  assert.deepEqual(samples(fake.card.own["KORG/blechtribe/Sample/e2sSample.all"]), [[501, "Snare"], [899, "Kick"]]);
  assert.deepEqual(page.errors, []);
});

test("several loops get one tempo; the new ones keep the category and stand beside the old ones", async () => {
  const page = await catalog();
  const loops = [["Break 125", 125], ["Beat", 100]].map(([name, bpm], i) => ({ slot: 500 + i, bytes: editEntry(entryFromWav(toWav16(drumTrack(bpm, 8, 1), RATE), 500 + i, name), { category: 15, oneShot: false }) }));
  const empty = emptySampleFile();
  await add(page, ["Live.all", applyPlan(empty, planChange(empty, parseSampleFile(empty), { add: loops }))], ["Kick.wav", wav({ frames: 70 })]);
  await toast(page, "Neu im Katalog: 3.");
  await page.check("#cee-cat-all");
  await page.locator("#cee-cat-batch").getByRole("button", { name: "Tempo ändern" }).click();
  await page.fill("#cee-tempo-bpm", "140");
  await page.getByRole("dialog").getByRole("button", { name: "Ändern" }).click();
  await toast(page, "Neu im Katalog: 2.");
  await page.waitForFunction(() => document.querySelectorAll("#cee-cat-list .cee-sf-row").length === 5);
  assert.deepEqual((await names(page)).sort(), ["Beat", "Beat_140", "Break 125", "Break_140", "Kick"]);
  await page.fill("#cee-cat-search", "140 bpm");
  assert.deepEqual((await names(page)).sort(), ["Beat_140", "Break_140"]);
  await page.locator("#cee-cat-batch").getByRole("button", { name: "Auswahl aufheben" }).click();
  await page.check("#cee-cat-all");
  await page.click("#cee-cat-build");
  await page.click("#cee-build-save");
  const made = parseSampleFile(await h.download(page, () => page.click('#cee-build-to [data-way="file"]'))).samples;
  assert.deepEqual(made.map(s => [s.name, recordFields(s.record.bytes).category, recordFields(s.record.bytes).oneShot]).sort(), [["Beat_140", 15, false], ["Break_140", 15, false]]);
  assert.deepEqual(page.errors, []);
});

test("a file of an ESX-1 brings its samples; one that is none is named", async () => {
  const page = await catalog();
  const sine = Int16Array.from({ length: 4410 }, (_, i) => 9000 * Math.sin(i / 9));
  const file = esxFile([{ name: "Esx Kick", audio: [sine] }, { name: "Bright", audio: [sine.map(x => x >> 1)], tuning: [12, 0] }]);
  await add(page, ["LIVE.ESX", file], ["leer.esx", new Uint8Array(10)]);
  const broken = page.locator("#cee-add-broken li");
  assert.match(await broken.innerText(), /leer\.esx.*ESX-1/);
  await page.getByRole("dialog").locator(".ui-dialog-foot").getByRole("button", { name: "Schließen" }).click();
  assert.deepEqual((await names(page)).sort(), ["Bright", "Esx Kick"]);
  assert.match(await rows(page).first().innerText(), /LIVE\.ESX/);
  await page.check("#cee-cat-all");
  await page.click("#cee-cat-build");
  await page.click("#cee-build-save");
  const made = parseSampleFile(await h.download(page, () => page.click('#cee-build-to [data-way="file"]'))).samples;
  assert.deepEqual(made.map(s => [s.name, s.rate, recordFields(s.record.bytes).tune]).sort(), [["Bright", 46722, 11], ["Esx Kick", 44100, 0]]);
  assert.deepEqual(page.errors, []);
});
