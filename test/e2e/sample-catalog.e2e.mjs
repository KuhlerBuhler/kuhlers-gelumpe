import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { connectReal, setUp } from "./harness.mjs";
import { fakeService, TOKEN } from "./support/fake-emu.mjs";
import { aiApp } from "./support/ai-app.mjs";
import { aiStatus } from "../support/ai-status.mjs";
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
import { applyPlan, editEntry, emptySampleFile, entryFromWav, parseSampleFile, planChange, recordFields, wavChunks } from "../../src/sample-file.mjs";

let h;
before(async () => { h = await setUp(); h.file("system.vsb", await makeFirmware()); });
after(async () => { await h.tearDown(); });

/** A sample file of [slot, name, frames, fields]; another length is another audio. */
const fileOf = rows => {
  const empty = emptySampleFile();
  return applyPlan(empty, planChange(empty, parseSampleFile(empty), { add: rows.map(([slot, name, frames, fields = {}]) => ({ slot, bytes: editEntry(entryFromWav(wav({ frames }), slot, name), fields) })) }));
};
/** The values of the audio of a sample, one channel of 16 bits. */
const audioOf = (bytes, sample) => {
  const { at, size } = wavChunks(bytes, sample.offset, sample.offset + sample.length).data;
  return Array.from({ length: size / 2 }, (_, i) => ((bytes[at + 2 * i] | bytes[at + 2 * i + 1] << 8) << 16) >> 16);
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
const rows = page => page.locator("#cee-sampleset .cee-sf-row");
const names = page => page.locator("#cee-sampleset .cee-sf-name input").evaluateAll(list => list.map(i => i.value));
const listed = page => page.locator("#cee-sampleset .cee-sf-row").evaluateAll(list => list.map(tr => [Number(tr.querySelector(".cee-sf-nr input").value), tr.querySelector(".cee-sf-name input").value]));
const catalogs = page => page.locator("#cee-catalogs tbody tr").evaluateAll(list => list.map(tr => tr.querySelector(".cee-sf-title-name").textContent));
async function start(query = "", options) {
  const page = await h.page(options);
  await page.goto(`${h.url}${query}#sample-catalog`);
  await page.locator("#cee-cat-new").waitFor();
  return page;
}
const pick = (page, files) => page.setInputFiles("#cee-add-files", files.map(([name, bytes]) => h.file(name, bytes)));
/** Makes a catalogue of the files, whose list then opens. */
async function create(page, ...files) {
  await page.click("#cee-cat-new");
  await pick(page, files);
  await rows(page).first().waitFor();
}
const home = async page => { await page.locator(".cee-crumb-link").click(); await page.locator("#cee-cat-new").waitFor(); };
const openCatalog = async (page, name) => { await page.locator("#cee-catalogs").getByRole("button", { name: new RegExp(`^${name}`) }).click(); await page.locator("#cee-sf-add").waitFor(); };
const catalogMenu = async (page, name, entry) => { await page.getByRole("button", { name: `Mehr zu ${name}`, exact: true }).click(); await page.getByRole("menuitem", { name: entry }).click(); };
const saveChanges = async page => { await page.click("#cee-sf-save"); await page.waitForFunction(() => document.querySelector("#cee-sf-job").hidden && document.querySelector("#cee-sf-save").disabled); };
/** One new sample opens in its window. */
const closeWindow = page => page.locator("#cee-sf-detail").getByRole("button", { name: "Schließen" }).click();
const fileOfOpen = page => h.download(page, () => page.click("#cee-sf-download"));

test("two catalogues with samples and patterns are there after a restart and give their files back byte for byte", async () => {
  const page = await start();
  const live = fileOf(Array.from({ length: 300 }, (_, i) => [500 + i + (i > 40 ? 7 : 0), `Kit ${i}`, 60 + i, { category: 2 + i % 16, tune: i % 24 - 12, oneShot: i % 3 > 0 }]));
  const techno = fileOf([[500, "Same", 60], [700, "Own", 999]]);
  const patterns = [patternsWith([500, 501]), patternsWith([700])];
  assert.deepEqual(await severeViolations(page), []);
  await create(page, ["Live.all", live], ["Live.e2sallpat", patterns[0]]);
  assert.equal(await rows(page).count(), 100, "the list shows a part");
  assert.deepEqual(await severeViolations(page), []);
  await home(page);
  await create(page, ["Techno.all", techno]);
  await home(page);
  await page.getByRole("button", { name: "Mehr zu Techno" }).click();
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("menuitem", { name: "Pattern-Datei dazulegen" }).click();
  await (await chooser).setFiles(h.file("Techno.e2sallpat", patterns[1]));
  await page.locator("#cee-catalogs", { hasText: "Techno.e2sallpat" }).waitFor();
  await page.reload();
  await page.locator("#cee-catalogs tbody tr").nth(1).waitFor();
  assert.deepEqual((await catalogs(page)).sort(), ["Live", "Techno"]);
  assert.deepEqual(await severeViolations(page), []);
  for (const [i, [name, all]] of [["Live", live], ["Techno", techno]].entries()) {
    assert.ok(Buffer.from(await h.download(page, () => catalogMenu(page, name, "Als Datei speichern"))).equals(all), `${name}: the samples`);
    assert.ok(Buffer.from(await h.download(page, () => catalogMenu(page, name, "Pattern-Datei speichern"))).equals(patterns[i]), `${name}: the patterns`);
  }
  assert.deepEqual(page.errors, []);
});

test("a catalogue is made empty, renamed, copied and deleted; the audio the copy shares stays", async () => {
  const page = await start();
  await page.click("#cee-cat-new");
  await page.click('#cee-add [data-way="empty"]');
  const ask = page.getByRole("dialog", { name: "Neuer Katalog" });
  await ask.getByRole("textbox").fill("Set");
  await ask.getByRole("button", { name: "Anlegen" }).click();
  await page.click("#cee-sf-add");
  await pick(page, [["Kick.wav", wav({ frames: 70 })]]);
  await closeWindow(page);
  await saveChanges(page);
  await home(page);
  await catalogMenu(page, "Set", "Duplizieren");
  await page.locator("#cee-catalogs tbody tr").nth(1).waitFor();
  await catalogMenu(page, "Set", "Umbenennen");
  await page.getByRole("dialog").getByRole("textbox").fill("Alt");
  await page.getByRole("dialog").getByRole("button", { name: "Umbenennen" }).click();
  await page.locator("#cee-catalogs", { hasText: "Alt" }).waitFor();
  await catalogMenu(page, "Alt", "Löschen");
  await page.getByRole("dialog", { name: "Alt löschen?" }).getByRole("button", { name: "Löschen" }).click();
  await page.waitForFunction(() => document.querySelectorAll("#cee-catalogs tbody tr").length === 1);
  await openCatalog(page, "Set 2");
  assert.deepEqual(samples(await fileOfOpen(page)), [[500, "Kick"]]);
  assert.deepEqual(page.errors, []);
});

test("a broken sample is named, the others are in the catalogue", async () => {
  const page = await start();
  const all = fileOf([[500, "Good", 100], [501, "Cut", 200]]);
  await create(page, ["Alt.all", all]);
  await page.click("#cee-sf-add");
  await pick(page, [["Kaputt.all", all.subarray(0, all.length - 50)], ["Kick.wav", wav({ frames: 70 })]]);
  await page.locator("#cee-add-broken li", { hasText: "502" }).waitFor();
  assert.match(await page.locator("#cee-add .ui-dialog-text").first().textContent(), /Schon im Katalog: 1/);
  await page.getByRole("dialog").locator("footer").getByRole("button", { name: "Schließen" }).click();
  await closeWindow(page);
  assert.deepEqual(await names(page), ["Good", "Cut", "Kick"]);
  assert.deepEqual(page.errors, []);
});

test("generated sounds and the tracks of the Stem Extractor are offered beside the other catalogues, one too long for a sample goes to the editor", async () => {
  const page = await h.page();
  const song = { created: 1700000000000, took: 1, model: "stems-4", bytes: 1 };
  await aiApp(page, aiStatus({ installed: ["stems-4"] }), {
    samples: [{ id: "1", name: "Warmer Bass mit Hall", title: "TrackType: Instrument, a warm bass", seconds: 1, created: 1700000000000, took: 1, bytes: 1 }],
    stems: [{ ...song, id: "2", title: "Kurz", seconds: 2, bpm: 125, stems: ["vocals", "drums"] }, { ...song, id: "3", title: "Lang", seconds: 200, stems: ["bass"] }],
  });
  await page.goto(`${h.url}#sample-catalog`);
  await create(page, ["Live.all", fileOf([[500, "Kick", 100]])]);
  await page.click("#cee-sf-add");
  await page.click('#cee-add [data-way="catalogs"]');
  const offered = page.locator("#cee-pick-list .cee-cat-name");
  await offered.first().waitFor();
  assert.deepEqual((await offered.allTextContents()).sort(), ["Bass Lang", "Gesang Kurz", "Schlagzeug Kurz", "Warmer Bass mit Hall"]);
  assert.deepEqual(await page.locator("#cee-pick-origin option").evaluateAll(list => list.map(option => option.value)), ["", "sample-ai", "stems"]);
  assert.deepEqual(await severeViolations(page), []);
  await page.selectOption("#cee-pick-origin", "stems");
  assert.equal(await offered.count(), 3);
  await page.check("#cee-pick-all");
  await page.getByRole("button", { name: "2 hinzufügen" }).waitFor();
  await page.selectOption("#cee-pick-origin", "sample-ai");
  await page.check("#cee-pick-all");
  await page.getByRole("button", { name: "3 hinzufügen" }).click();
  await rows(page).nth(3).waitFor();
  assert.deepEqual((await names(page)).sort(), ["Gesang Kurz", "Kick", "Schlagzeug Kurz", "Warmer Bass mit"]);

  await page.click("#cee-sf-add");
  await page.click('#cee-add [data-way="catalogs"]');
  await page.getByRole("checkbox", { name: "Warmer Bass mit Hall auswählen" }).check();
  await page.getByRole("button", { name: "1 hinzufügen" }).click();
  await toast(page, "Schon im Katalog: 1");
  assert.equal(await rows(page).count(), 4);

  await page.click("#cee-sf-add");
  await page.click('#cee-add [data-way="catalogs"]');
  await page.locator("#cee-pick-list tr", { hasText: "Bass Lang" }).getByRole("button", { name: "Im Editor öffnen" }).click();
  await page.locator("#cee-area-sample-editor", { hasText: "Bass Lang" }).waitFor();
  assert.deepEqual(page.errors, []);
});

test("other catalogues offer only audio the open one lacks, each once, and it lands on a free slot", async () => {
  const page = await start();
  await create(page, ["Live.all", fileOf([[500, "Kick", 100], [501, "Snare", 120], [502, "Hat", 140]])]);
  await home(page);
  await page.click("#cee-cat-new");
  await pick(page, [["Alt.all", fileOf([[500, "Hat alt", 140], [501, "Clap", 160]])], ["Beat.wav", toWav16(drumTrack(125, 8, 1), RATE)]]);
  await page.locator("#cee-catalogs tbody tr").nth(2).waitFor();
  assert.equal(await page.locator("#cee-catalogs tbody tr").count(), 3, "one catalogue per file, one for the WAV");
  await page.click("#cee-cat-new");
  await pick(page, [["Neu.all", fileOf([[500, "Bumm", 100]])]]);
  await rows(page).first().waitFor();
  await page.click("#cee-sf-add");
  await page.click('#cee-add [data-way="catalogs"]');
  const offered = page.locator("#cee-pick-list .cee-cat-name");
  await offered.first().waitFor();
  const got = (await offered.allTextContents()).sort();
  assert.equal(got.length, 4);
  assert.deepEqual(got.filter(name => !name.startsWith("Hat")), ["Beat", "Clap", "Snare"], "the kick is here already, under another name");
  assert.match(await page.locator("#cee-pick-list tr", { hasText: "Hat" }).locator(".cee-sf-origin").textContent(), /Alt.*Live|Live.*Alt/);
  assert.deepEqual(await severeViolations(page), []);
  await page.fill("#cee-pick-search", "125 bpm");
  assert.deepEqual(await offered.allTextContents(), ["Beat"]);
  await page.check("#cee-pick-all");
  await page.fill("#cee-pick-search", "");
  await page.selectOption("#cee-pick-origin", { label: "Live" });
  await page.getByRole("checkbox", { name: "Snare auswählen" }).check();
  await page.getByRole("button", { name: "2 hinzufügen" }).click();
  await rows(page).nth(2).waitFor();
  assert.deepEqual((await listed(page)).sort(), [[501, "Bumm"], [502, "Snare"], [503, "Beat"]]);
  await saveChanges(page);
  await page.fill("#cee-sf-search", "125 bpm");
  assert.deepEqual(await names(page), ["Beat"], "what is known of the audio comes along");
  assert.deepEqual(page.errors, []);
});

test("a click on the waveform opens the sample in a window; the changed sound keeps its slot and values, an open change is asked about", async () => {
  const page = await start();
  await create(page, ["Live.all", fileOf([[640, "Tone", 48000, { category: 5 }], [641, "Other", 24000]])]);
  const window = page.locator("#cee-sf-detail");
  const open = async () => { await rows(page).first().locator(".cee-sf-wave").click(); await page.locator("#cee-cut-result").waitFor(); };
  const turn = async () => { await window.getByRole("tab", { name: "Klang" }).click(); await window.getByRole("button", { name: "Umdrehen" }).click(); };
  const old = Uint8Array.from(await fileOfOpen(page));
  const before = parseSampleFile(old).samples;

  await open();
  assert.equal(await page.locator("#cee-sf-detail-save").isDisabled(), true, "nothing is changed yet");
  await window.getByRole("button", { name: "Mehr zu Tone" }).click();
  await page.keyboard.press("Escape");
  assert.equal(await page.getByRole("menu").count(), 0);
  assert.equal(await window.isVisible(), true, "Escape closes the menu alone");

  await turn();
  await page.keyboard.press("Escape");
  const question = page.locator("dialog[open]", { hasText: "noch nicht gespeichert" });
  await question.getByRole("button", { name: "Abbrechen" }).click();
  assert.equal(await window.isVisible(), true, "the change is still there");
  await window.getByRole("button", { name: "Schließen" }).click();
  await question.getByRole("button", { name: "Verwerfen" }).click();
  await window.waitFor({ state: "detached" });
  assert.deepEqual(parseSampleFile(await fileOfOpen(page)).samples.map(x => [...x.record.bytes]), before.map(x => [...x.record.bytes]), "nothing was saved");

  await open();
  await turn();
  await page.click("#cee-sf-detail-save");
  await window.waitFor({ state: "detached" });
  await page.waitForFunction(() => document.querySelector("#cee-sf-job").hidden && document.querySelector("#cee-sf-save").disabled);
  const bytes = Uint8Array.from(await fileOfOpen(page));
  const after = parseSampleFile(bytes).samples;
  assert.deepEqual(after.map(x => [x.slot, x.name, x.record.bytes[18]]), before.map(x => [x.slot, x.name, x.record.bytes[18]]));
  assert.equal(after[0].record.bytes[18], 5);
  const turned = audioOf(old, before[0]).reverse();
  assert.ok(audioOf(bytes, after[0]).every((x, i) => Math.abs(x - turned[i]) <= 1), "the sound runs backwards");
  assert.deepEqual(audioOf(bytes, after[1]), audioOf(old, before[1]), "the other one is untouched");
  assert.deepEqual(page.errors, []);
});

test("the magnet in the head of the sample window puts a picked stretch on the beat, or leaves it where it is put", async () => {
  const page = await start();
  await page.click("#cee-cat-new");
  await page.setInputFiles("#cee-add-files", h.file("Break.wav", toWav16(drumTrack(125, 4, 1), RATE)));
  await rows(page).first().locator(".cee-sf-wave").click();
  const magnet = page.getByRole("button", { name: "Am Takt einrasten" });
  await page.waitForFunction(() => document.querySelector("#cee-cut-snap")?.disabled === false);
  const box = await page.locator("#cee-cut-wave").boundingBox();
  const pickFrom = async share => {
    await page.mouse.click(box.x + box.width * 0.85, box.y + box.height * 0.5);
    await page.locator("#cee-cut-from").waitFor({ state: "hidden" });
    await page.mouse.move(box.x + box.width * share, box.y + box.height * 0.5);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width * 0.6, box.y + box.height * 0.5, { steps: 4 });
    await page.mouse.up();
    return Number(await page.locator("#cee-cut-from").getAttribute("aria-valuenow"));
  };
  const onBeat = await pickFrom(0.255);
  assert.equal(await pickFrom(0.26), onBeat);
  await magnet.click();
  assert.equal(await magnet.getAttribute("aria-pressed"), "false");
  const [near, far] = [await pickFrom(0.255), await pickFrom(0.26)];
  assert.ok(far > near && near !== onBeat, `${onBeat} ${near} ${far}`);
  assert.deepEqual(page.errors, []);
});

test("the loop start has a flag of its own: it moves with a cut and is saved with the sample", async () => {
  const page = await start();
  await create(page, ["Live.all", fileOf([[640, "Tone", 48000], [641, "Other", 24000]])]);
  const window = page.locator("#cee-sf-detail");
  const flag = page.locator("#cee-cut-mark");
  const open = async () => { await rows(page).first().locator(".cee-sf-wave").click(); await page.waitForFunction(() => document.querySelector("#cee-cut-wave")?.ariaValueMax === "1000"); };
  const at = async () => Number(await flag.getAttribute("aria-valuenow"));
  const save = async () => { await page.click("#cee-sf-detail-save"); await window.waitFor({ state: "detached" }); await page.waitForFunction(() => document.querySelector("#cee-sf-job").hidden && document.querySelector("#cee-sf-save").disabled); };
  const head = async () => { const { record: { bytes }, frames } = parseSampleFile(Uint8Array.from(await fileOfOpen(page))).samples[0]; const view = new DataView(bytes.buffer, bytes.byteOffset); return { oneShot: bytes[52], loop: view.getUint32(44, true) / 2, end: view.getUint32(48, true) / 2, frames }; };

  await open();
  assert.equal(await flag.isVisible(), false, "a one-shot has none");
  await window.getByText("Loop-Punkt").click();
  await flag.waitFor();
  const wave = await page.locator("#cee-cut-wave").boundingBox();
  const grip = await flag.locator("span").boundingBox();
  const y = grip.y + grip.height / 2;
  await page.mouse.move(grip.x + 10, y);
  await page.mouse.down();
  await page.mouse.move(grip.x + 10 + wave.width / 2, y, { steps: 4 });
  await page.mouse.up();
  assert.ok(Math.abs(await at() - 500) <= 20, String(await at()));
  await save();
  const first = await head();
  assert.deepEqual([first.oneShot, first.end, first.frames], [0, 47999, 48000]);
  assert.ok(Math.abs(first.loop - 24000) <= 1000, String(first.loop));

  await open();
  assert.ok(Math.abs(await at() - first.loop / 48) <= 1, "it is where it was saved");
  await page.mouse.move(wave.x + wave.width * 0.1, wave.y + wave.height * 0.6);
  await page.mouse.down();
  await page.mouse.move(wave.x + wave.width * 0.3, wave.y + wave.height * 0.6, { steps: 4 });
  await page.mouse.up();
  await window.getByRole("button", { name: "Herausschneiden" }).click();
  await save();
  const cut = await head();
  assert.ok(cut.frames < 40000);
  assert.equal(cut.loop, first.loop - (48000 - cut.frames), "the same place in the sound");
  assert.deepEqual(page.errors, []);
});

test("a sample the patterns play is removed only after a question; the gap is filled from another catalogue", async () => {
  const page = await start();
  await create(page, ["Alt.all", fileOf([[500, "Kick", 100], [505, "Lost", 200], [600, "Unused", 300]])]);
  await home(page);
  await create(page, ["Live.all", fileOf([[500, "Kick", 100], [501, "Hat", 150]])], ["Live.e2sallpat", patternsWith([500, 505], [505])]);
  assert.match(await page.locator("#cee-sf-gaps").textContent(), /506/);
  await page.selectOption("#cee-sf-used", { label: "In keinem Pattern" });
  assert.deepEqual(await names(page), ["Hat"]);
  await page.selectOption("#cee-sf-used", { label: "Alle Samples" });
  const remove = async (name, answer) => {
    await page.getByRole("button", { name: `Mehr zu ${name}` }).click();
    await page.getByRole("menuitem", { name: "Entfernen" }).click();
    if (answer) await page.getByRole("dialog", { name: "Deine Patterns spielen das" }).getByRole("button", { name: answer }).click();
  };
  await remove("Hat");
  await remove("Kick", "Abbrechen");
  assert.deepEqual(await names(page), ["Kick"]);
  await remove("Kick", "Entfernen");
  await rows(page).first().waitFor({ state: "detached" });
  assert.match(await page.locator("#cee-sf-gaps").textContent(), /501, 506/);
  await page.click("#cee-sf-fill");
  await page.getByRole("button", { name: "Alt, 2 von 2" }).click();
  await rows(page).nth(1).waitFor();
  assert.deepEqual(await listed(page), [[501, "Kick"], [506, "Lost"]]);
  assert.equal(await page.locator("#cee-sf-gaps").count(), 0);
  assert.deepEqual(page.errors, []);
});

test("the samples of the Electribe become a catalogue; audio that is here already is taken from here", async () => {
  const page = await start("?card", { device: true });
  await page.evaluate(() => window.__ceeStubReady);
  const device = fileOf([[500, "Kick", 100], [505, "Long", 20000], [600, "Unused", 300]]);
  await page.evaluate(([n, b]) => window.__ceeCard.set(n, Uint8Array.from(b)), [SAMPLE_FILE, Array.from(device)]);
  await connectReal(page);
  await page.click("#cee-tab-sample-catalog");
  await create(page, ["Alt.all", fileOf([[500, "Anders", 20000]])]);
  await home(page);
  await page.click("#cee-cat-new");
  await page.click('#cee-add [data-way="device"]');
  await rows(page).nth(2).waitFor();
  assert.deepEqual(await names(page), ["Kick", "Long", "Unused"]);
  assert.ok(Buffer.from(await fileOfOpen(page)).equals(device), "the catalogue is the file of the Electribe");
  assert.deepEqual(page.errors, []);
});

test("a catalogue is written to the emulator with its patterns; what was there becomes a catalogue first", async t => {
  const fake = await fakeService(new URL(h.url).origin);
  t.after(() => fake.server.close());
  const old = fileOf([[700, "Old", 80]]);
  fake.card.own["KORG/blechtribe/Sample/e2sSample.all"] = Buffer.from(old);
  const page = await h.page();
  await page.goto(`${h.url}#emu=${fake.port}:${TOKEN}`);
  fake.broadcast("status", { state: "running", booted: true, device_ms: 5000, speed: 1 });
  await page.click("#cee-tab-sample-catalog");
  const patterns = patternsWith([500]);
  await create(page, ["Live.all", fileOf([[500, "Kick", 100], [501, "Snare", 120]])], ["Live.e2sallpat", patterns]);
  const nr = page.getByRole("spinbutton", { name: "Platz, Snare" });
  await nr.fill("900");
  await nr.press("Enter");
  await page.click("#cee-sf-write");
  await page.click('#cee-write [data-way="emulator"]');
  await page.locator("#cee-write", { hasText: "Dort liegen jetzt 1 Samples" }).waitFor();
  assert.deepEqual(await severeViolations(page), []);
  assert.deepEqual(samples(fake.card.own["KORG/blechtribe/Sample/e2sSample.all"]), [[700, "Old"]], "nothing is written before the answer");
  await page.click("#cee-write-go");
  await page.locator("#cee-write", { hasText: "IMPORT ALL PATTERN" }).locator(".ui-dialog-foot").getByRole("button", { name: "Schließen" }).click();
  await page.getByRole("dialog", { name: "Emulator neu starten?" }).getByRole("button", { name: "Abbrechen" }).click();
  assert.deepEqual(samples(fake.card.own["KORG/blechtribe/Sample/e2sSample.all"]), [[500, "Kick"], [899, "Snare"]], "with the change that was open");
  assert.ok(Buffer.from(fake.card.own["KORG/blechtribe/Patterns/Live.e2sallpat"]).equals(Buffer.from(patterns)));
  await home(page);
  await openCatalog(page, "Emulator");
  assert.ok(Buffer.from(await fileOfOpen(page)).equals(old));
  assert.deepEqual(page.errors, []);
});

test("patterns of a blue Electribe show the samples they play and are not written to a red one", async t => {
  const fake = await fakeService(new URL(h.url).origin);
  t.after(() => fake.server.close());
  const page = await h.page();
  await page.goto(`${h.url}#emu=${fake.port}:${TOKEN}`);
  fake.broadcast("status", { state: "running", booted: true, device_ms: 5000, speed: 1 });
  await page.click("#cee-tab-sample-catalog");
  const patterns = patternsWith([410]);
  patterns.set(Buffer.from(PATTERN_FILE.blueDevice), 0x10);
  await create(page, ["Live.all", fileOf([[500, "Kick", 100], [501, "Snare", 120]])], ["Live.e2allpat", patterns]);
  await page.selectOption("#cee-sf-used", { label: "In Patterns benutzt" });
  assert.deepEqual(await names(page), ["Snare"]);
  await page.click("#cee-sf-write");
  await page.click('#cee-write [data-way="emulator"]');
  await page.locator("#cee-write", { hasText: "Live.e2allpat bleibt im Katalog, die Patterns sind für die andere Electribe." }).waitFor();
  await page.click("#cee-write-go");
  await page.getByRole("dialog", { name: "Emulator neu starten?" }).getByRole("button", { name: "Abbrechen" }).click();
  assert.deepEqual(samples(fake.card.own["KORG/blechtribe/Sample/e2sSample.all"]), [[500, "Kick"], [501, "Snare"]]);
  assert.ok(!Object.keys(fake.card.own).some(path => path.endsWith("allpat")));
  assert.deepEqual(page.errors, []);
});

test("one imported sample opens in its window and is saved from there, several can be shown alone, also after saving", async () => {
  const page = await start();
  await create(page, ["Live.all", fileOf(Array.from({ length: 120 }, (_, i) => [500 + i, `S${i}`, 50 + i]))]);
  const add = async (...files) => { await page.click("#cee-sf-add"); await pick(page, files); };
  assert.equal(await page.locator("#cee-sf-used").isVisible(), false, "nothing is new, no patterns");
  await page.fill("#cee-sf-search", "S1");
  await add(["Solo.wav", wav({ frames: 400 })]);
  const window = page.getByRole("dialog", { name: "Solo" });
  await window.locator("#cee-cut-result").waitFor();
  assert.equal(await window.locator("#cee-sf-detail-save").isEnabled(), true);
  assert.equal(await page.inputValue("#cee-sf-search"), "", "a search that hides it is gone");
  const visible = () => page.locator('.cee-sf-table tr[data-slot="620"]').evaluate(row => { const { top, bottom } = row.getBoundingClientRect(); return top >= 0 && bottom <= innerHeight; });
  assert.equal(await visible(), true, "the list stands at the sample, behind its first page");
  await window.locator("#cee-sf-detail-save").click();
  await page.waitForFunction(() => document.querySelector("#cee-sf-job").hidden && document.querySelector("#cee-sf-save").disabled);
  assert.deepEqual(samples(await fileOfOpen(page)).at(-1), [620, "Solo"]);

  await add(["A.wav", wav({ frames: 410 })], ["B.wav", wav({ frames: 420 })]);
  await page.locator("#cee-sf-more").waitFor({ state: "detached" });
  await page.selectOption("#cee-sf-used", { label: "Nur neue" });
  assert.deepEqual(await names(page), ["Solo", "A", "B"]);
  assert.deepEqual(await severeViolations(page), []);
  await saveChanges(page);
  assert.deepEqual(await names(page), ["Solo", "A", "B"], "saved they are still the new ones");
  await page.selectOption("#cee-sf-used", { label: "Alle Samples" });
  assert.equal(await rows(page).count(), 100);
  assert.deepEqual(page.errors, []);
});

test("a catalogue is ordered by category; its patterns still play their samples, undo takes it back", async () => {
  const page = await start();
  const patterns = patternsWith([500, 501, 510], [503]);
  await create(page, ["Live.all", fileOf([[500, "Hat", 100, { category: 7 }], [501, "Kick", 110, { category: 2 }], [503, "Snare", 120, { category: 4 }], [504, "Kick 2", 130, { category: 2 }]])], ["Live.e2sallpat", patterns]);
  const order = page.locator("#cee-sf-order");
  await order.click();
  await toast(page, "Geordnet. Die Patterns in diesem Katalog spielen weiter ihre Samples.");
  assert.equal(await order.isDisabled(), true, "in order already");
  const ordered = [[501, "Kick"], [502, "Kick 2"], [503, "Snare"], [504, "Hat"]];
  assert.deepEqual(await listed(page), ordered);
  assert.match(await page.locator("#cee-sf-gaps").textContent(), /511/);
  await page.selectOption("#cee-sf-used", { label: "In Patterns benutzt" });
  assert.deepEqual(await names(page), ["Kick", "Snare", "Hat"]);
  await page.selectOption("#cee-sf-used", { label: "Alle Samples" });
  await page.click("#cee-sf-undo");
  assert.deepEqual(await names(page), ["Hat", "Kick", "Snare", "Kick 2"]);
  await page.click("#cee-sf-redo");
  await saveChanges(page);
  assert.deepEqual(await listed(page), ordered);
  await home(page);
  const moved = await h.download(page, () => catalogMenu(page, "Live", "Pattern-Datei speichern"));
  assert.ok(Buffer.from(moved).equals(Buffer.from(patternsWith([503, 500, 510], [502]))));
  assert.deepEqual(page.errors, []);
});

test("a catalogue without patterns is ordered only after a question", async () => {
  const page = await start();
  await create(page, ["Live.all", fileOf([[500, "Hat", 100, { category: 7 }], [501, "Kick", 110, { category: 2 }]])]);
  const answer = async name => {
    await page.click("#cee-sf-order");
    const ask = page.getByRole("dialog", { name: "Katalog ohne Patterns" });
    await ask.getByText("Pattern-Datei dazulegen").waitFor();
    assert.deepEqual(await severeViolations(page), []);
    await ask.getByRole("button", { name }).click();
    await ask.waitFor({ state: "hidden" });
  };
  await answer("Abbrechen");
  assert.deepEqual(await names(page), ["Hat", "Kick"]);
  await answer("Trotzdem ordnen");
  await page.locator("#cee-sf-order:disabled").waitFor();
  assert.deepEqual(await listed(page), [[501, "Kick"], [502, "Hat"]]);
  assert.deepEqual(page.errors, []);
});

test("several loops get one tempo; the new ones keep the category and stand beside the old ones", async () => {
  const page = await start();
  const loops = [["Break 125", 125], ["Beat", 100]].map(([name, bpm], i) => ({ slot: 500 + i, bytes: editEntry(entryFromWav(toWav16(drumTrack(bpm, 8, 1), RATE), 500 + i, name), { category: 15, oneShot: false }) }));
  const empty = emptySampleFile();
  await create(page, ["Live.all", applyPlan(empty, planChange(empty, parseSampleFile(empty), { add: [...loops, { slot: 502, bytes: entryFromWav(wav({ frames: 70 }), 502, "Kick") }] }))]);
  await page.check("#cee-sf-all");
  await page.locator("#cee-sf-batch").getByRole("button", { name: "Tempo ändern" }).click();
  await page.fill("#cee-tempo-bpm", "140");
  assert.deepEqual(await severeViolations(page), []);
  await page.click("#cee-tempo-play");
  await page.locator("#cee-tempo-play[title=Stopp]").waitFor();
  await page.getByRole("dialog").getByRole("button", { name: "Ändern" }).click();
  await rows(page).nth(4).waitFor();
  assert.deepEqual(await names(page), ["Break 125", "Beat", "Kick", "Break_140", "Beat_140"]);
  await page.fill("#cee-sf-search", "140 bpm");
  assert.deepEqual((await names(page)).sort(), ["Beat_140", "Break_140"]);
  await saveChanges(page);
  const made = parseSampleFile(await fileOfOpen(page)).samples.slice(3);
  assert.deepEqual(made.map(s => [s.name, recordFields(s.record.bytes).category, recordFields(s.record.bytes).oneShot]).sort(), [["Beat_140", 15, false], ["Break_140", 15, false]]);
  assert.deepEqual(page.errors, []);
});

test("a file of an ESX-1 becomes a catalogue; one that is none is named", async () => {
  const page = await start();
  const sine = Int16Array.from({ length: 4410 }, (_, i) => 9000 * Math.sin(i / 9));
  const file = esxFile([{ name: "Esx Kick", audio: [sine] }, { name: "Bright", audio: [sine.map(x => x >> 1)], tuning: [12, 0] }]);
  await page.click("#cee-cat-new");
  await pick(page, [["LIVE.ESX", file], ["leer.esx", new Uint8Array(10)]]);
  const broken = page.locator("#cee-add-broken li");
  assert.match(await broken.innerText(), /leer\.esx.*ESX-1/);
  await page.getByRole("dialog").locator(".ui-dialog-foot").getByRole("button", { name: "Schließen" }).click();
  await rows(page).nth(1).waitFor();
  assert.match(await page.locator("#cee-nav-title").innerText(), /LIVE/);
  const made = parseSampleFile(await fileOfOpen(page)).samples;
  assert.deepEqual(made.map(s => [s.name, s.rate, recordFields(s.record.bytes).tune]), [["Esx Kick", 44100, 0], ["Bright", 46722, 11]]);
  assert.deepEqual(page.errors, []);
});

test("sounds of the older collection become the catalogue Meine Sounds, once", async () => {
  const page = await h.page();
  await page.goto(h.url);
  const sounds = [["Kick", wav({ frames: 70 })], ["Snare", wav({ frames: 90 })]].map(([name, bytes]) => [name, Array.from(bytes)]);
  await page.evaluate(async list => {
    const request = indexedDB.open("cee.sounds", 2);
    request.onupgradeneeded = () => { request.result.createObjectStore("sounds", { keyPath: "id", autoIncrement: true }); request.result.createObjectStore("audio"); };
    const db = await new Promise(done => { request.onsuccess = () => done(request.result); });
    const tx = db.transaction(["sounds", "audio"], "readwrite");
    for (const [i, [name, bytes]] of list.entries()) { tx.objectStore("sounds").put({ id: i + 1, name }); tx.objectStore("audio").put(Uint8Array.from(bytes), i + 1); }
    await new Promise(done => { tx.oncomplete = done; });
    db.close();
  }, sounds);
  await page.click("#cee-tab-sample-catalog");
  await openCatalog(page, "Meine Sounds");
  assert.deepEqual(await listed(page), [[501, "Kick"], [502, "Snare"]]);
  await page.reload();
  await page.locator("#cee-catalogs tbody tr").first().waitFor();
  assert.deepEqual(await catalogs(page), ["Meine Sounds"]);
  assert.deepEqual(page.errors, []);
});
