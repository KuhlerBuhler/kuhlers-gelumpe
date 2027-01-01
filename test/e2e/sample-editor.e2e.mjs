import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { connectReal, setUp } from "./harness.mjs";
import { fakeService, TOKEN } from "./support/fake-emu.mjs";
import { severeViolations } from "./support/axe.mjs";
import { makeFirmware } from "../helpers.mjs";
import { file } from "../support/sample-file.mjs";
import { drumTrack, RATE } from "../loop-audio.mjs";
import { toWav16 } from "../../src/loop-cut.mjs";
import { SAMPLE_FILE } from "../../src/device.mjs";
import { BLUE_MAX, FIRST_USER, parseSampleFile } from "../../src/sample-file.mjs";

let h;
before(async () => { h = await setUp(); h.file("system.vsb", await makeFirmware()); });
after(async () => { await h.tearDown(); });

async function pick(page, name, wav) {
  await page.setInputFiles("#cee-edit-file", h.file(name, wav));
  await page.locator("#cee-edit-result").waitFor();
}
async function open(bpm = 125, seconds = 20) {
  const page = await h.page();
  await page.goto(`${h.url}#loop`);
  await page.locator("#cee-area-sample-editor").waitFor();
  assert.equal(await page.locator("#cee-edit-result").isVisible(), false, "the page starts with the upload field alone");
  await pick(page, "Mein Track.wav", toWav16(drumTrack(bpm, seconds, 1)));
  return page;
}
/** A quiet tone in which the sample at each place can be told from its neighbours, as a WAV. */
const tone = seconds => toWav16([0, 1].map(c => Float32Array.from({ length: seconds * RATE }, (_, i) => 0.4 * Math.sin(i / (23 + c * 8)) + 0.2 * Math.sin(i / 901))), RATE);
const samplesOf = wav => new Int16Array(wav.buffer.slice(wav.byteOffset + 44, wav.byteOffset + wav.length));
const names = page => page.locator(".cee-sf-row .cee-sf-name input").evaluateAll(list => list.map(i => i.value));
const bars = (page, count) => page.locator(`#cee-edit-bars input[value="${count}"]`).check({ force: true });
const way = async (page, to) => { await page.click("#cee-edit-save"); await page.click(`#cee-save [data-way="${to}"]`); };
/** The picked stretch in samples, from its two handles. */
const picked = async page => {
  // The waveform draws itself with the next frame.
  await page.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))));
  return page.locator(".cee-wave-handle").evaluateAll(list => list.map(n => Number(n.getAttribute("aria-valuenow")) * 48));
};
async function drag(page, from, to) {
  const wave = page.locator("#cee-edit-wave");
  await wave.scrollIntoViewIfNeeded();
  const box = await wave.boundingBox();
  await page.mouse.move(box.x + box.width * from, box.y + 60);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * to, box.y + 60, { steps: 4 });
  await page.mouse.up();
}

test("a track shows its tempo; the saved loop has the picked number of bars", async () => {
  const page = await open();
  assert.equal(await page.locator("#cee-nav-title").textContent(), "Editor");
  assert.ok(Math.abs(Number(await page.inputValue("#cee-edit-bpm")) - 125) < 0.3, await page.inputValue("#cee-edit-bpm"));
  assert.deepEqual(await severeViolations(page), []);
  for (const count of [4, 1]) {
    await bars(page, count);
    const wav = await h.download(page, () => way(page, "wav"));
    const seconds = (wav.length - 44) / 2 / RATE;
    assert.ok(Math.abs(seconds - (count * 4 * 60) / 125) < 0.02, `${count} bars: ${seconds} s`);
  }
  await page.click("#cee-edit-play");
  assert.equal(await page.locator("#cee-edit-play").textContent(), "Stopp");
  await page.click("#cee-tab-sampleset");
  assert.equal(await page.locator("#cee-edit-play").textContent(), "Abspielen", "leaving the page ends the playback");
  assert.deepEqual(page.errors, []);
});

test("a new tempo makes the sound shorter or longer at the same pitch; the track's own tempo takes it back", async () => {
  const page = await open();
  const shown = async () => [Number(await page.inputValue("#cee-edit-bpm")), Number(await page.inputValue("#cee-edit-new-bpm"))];
  const enter = async (id, value) => { await page.fill(id, String(value)); await page.press(id, "Enter"); };
  const becomes = (id, value) => page.waitForFunction(([at, want]) => document.querySelector(at).value === want && !document.querySelector("#cee-edit-result").inert, [id, value]);
  const loop = () => h.download(page, () => way(page, "wav"));
  const [track, same] = await shown();
  assert.equal(same, track, "as the track until it is changed");
  await bars(page, 4);
  const own = await loop();
  const places = await picked(page);
  await enter("#cee-edit-new-bpm", 160);
  await becomes("#cee-edit-new-bpm", "160.0");
  assert.deepEqual(await shown(), [track, 160], "the track keeps its tempo");
  const fast = await loop();
  assert.ok(Math.abs((fast.length - 44) / (own.length - 44) - track / 160) < 0.003, `${fast.length} of ${own.length}`);
  assert.ok((await picked(page)).every((at, i) => Math.abs(at - (places[i] * track) / 160) < 100), "the same bars stay picked");
  assert.equal(await page.locator('#cee-edit-bars input[value="4"]').isChecked(), true);
  await enter("#cee-edit-new-bpm", 20);
  assert.deepEqual(await shown(), [track, 160], "out of range");
  await page.click("#cee-edit-undo");
  assert.deepEqual(await shown(), [track, track]);
  assert.deepEqual(await picked(page), places);
  await page.click("#cee-edit-redo");
  assert.deepEqual(await shown(), [track, 160]);
  await enter("#cee-edit-new-bpm", 100);
  await becomes("#cee-edit-new-bpm", "100.0");
  await page.click("#cee-edit-undo");
  assert.deepEqual(await shown(), [track, track], "the second tempo took the place of the first");
  await page.click("#cee-edit-redo");
  await enter("#cee-edit-new-bpm", track);
  await becomes("#cee-edit-new-bpm", track.toFixed(1));
  await bars(page, 4);
  assert.deepEqual(await loop(), own);
  assert.deepEqual(page.errors, []);
});

test("the key of a track is shown with its root note", async () => {
  const page = await h.page();
  await page.goto(`${h.url}#sample-editor`);
  const notes = [57, 60, 64, 69].map(note => 440 * 2 ** ((note - 69) / 12));
  await pick(page, "Akkord.wav", toWav16(Float32Array.from({ length: 4 * RATE }, (_, i) => notes.reduce((sum, hz) => sum + 0.2 * Math.sin((2 * Math.PI * hz * i) / RATE), 0)), RATE));
  assert.match(await page.locator("#cee-edit-key").textContent(), /^a-Moll\s·\sA3$/);
});

test("a stretch is cut out of the middle, brought back and cut again; the rest is saved as it was", async () => {
  const page = await h.page();
  await page.goto(`${h.url}#sample-editor`);
  const wav = tone(4);
  await pick(page, "Ton.wav", wav);
  await drag(page, 0.3, 0.6);
  const [from, to] = await picked(page);
  assert.ok(Math.abs(from - 1.2 * RATE) < 0.05 * RATE && Math.abs(to - 2.4 * RATE) < 0.05 * RATE, `${from} to ${to}`);
  await page.click("#cee-edit-cut");
  assert.equal(await page.locator("#cee-edit-cut").isVisible(), false, "nothing is picked after the cut");
  await page.click("#cee-edit-undo");
  assert.deepEqual(await picked(page), [from, to], "undo brings the picked stretch back too");
  const whole = samplesOf(await h.download(page, () => way(page, "wav")));
  assert.equal(whole.length, 4 * RATE * 2);
  await page.click("#cee-edit-cut");
  const was = samplesOf(wav);
  const now = samplesOf(await h.download(page, () => way(page, "wav")));
  assert.ok(Math.abs(was.length - now.length - (to - from) * 2) <= 200, `${was.length} to ${now.length}`);
  const near = (a, b) => a.every((v, i) => Math.abs(v - b[i]) <= 1);
  assert.ok(near(now.subarray(0, (from - RATE / 100) * 2), was), "what is before the cut stays");
  assert.ok(near(now.subarray(-(4 * RATE - to - RATE / 100) * 2), was.subarray(-(4 * RATE - to - RATE / 100) * 2)), "what is behind it moves up");
  assert.deepEqual(page.errors, []);
});

test("a cut on the beat takes whole beats; without the switch it goes where it is put", async () => {
  const page = await open(120, 10);
  await drag(page, 0.302, 0.568);
  const beat = RATE / 2;
  const off = ([from, to]) => Math.abs((to - from) / beat - Math.round((to - from) / beat)) * beat;
  assert.ok(off(await picked(page)) < 100, String(await picked(page)));
  await page.locator("#cee-edit-snap").uncheck({ force: true });
  await drag(page, 0.7, 0.966);
  assert.ok(off(await picked(page)) > 1000, String(await picked(page)));
});

test("a loop goes into the open sample file, or waits for the next one that is opened", async () => {
  const page = await open();
  await bars(page, 2);
  await way(page, "samples");
  await page.locator("#cee-area-sampleset").waitFor();
  await page.locator("#app-toasts .cee-toast", { hasText: "Mein Track_125" }).waitFor();
  await page.setInputFiles("#cee-sf-file", h.file("e2sSample.all", file({ 500: "Kick" })));
  await page.locator(".cee-sf-row").nth(1).waitFor();
  assert.deepEqual(await names(page), ["Kick", "Mein Track_125"]);
  assert.equal(await page.locator("#cee-sf-save").isDisabled(), false, "the loop is a change to save");
  await page.click("#cee-tab-sample-editor");
  await way(page, "samples");
  await page.locator(".cee-sf-row").nth(2).waitFor();
  assert.deepEqual(await names(page), ["Kick", "Mein Track_125", "Mein Track_125"]);
  assert.deepEqual(page.errors, []);
});

test("a sound goes straight onto the card of the connected Electribe, into the next free slot", async () => {
  const page = await h.page({ device: true });
  await page.goto(`${h.url}?card#device`);
  await page.evaluate(() => window.__ceeStubReady);
  const old = file({ 500: "Kick", 501: "Snare" });
  await page.evaluate(([n, b]) => window.__ceeCard.set(n, Uint8Array.from(b)), [SAMPLE_FILE, Array.from(old)]);
  await connectReal(page);
  await page.click("#cee-tab-sample-editor");
  await pick(page, "Ton.wav", tone(1));
  await way(page, "device");
  await page.locator("#cee-save-slot").waitFor();
  assert.equal(await page.locator("#cee-save-slot option:checked").textContent(), "Platz 503");
  assert.deepEqual(await severeViolations(page), []);
  await page.click("#cee-save-go");
  await page.locator("#app-toasts .cee-toast", { hasText: "Ton liegt auf Platz 503. Die Electribe lädt Samples nur beim Start" }).waitFor();
  const card = Uint8Array.from(await page.evaluate(n => Array.from(window.__ceeCard.get(n)), SAMPLE_FILE));
  assert.deepEqual(parseSampleFile(card).samples.map(s => [s.slot, s.name, s.channels]), [[500, "Kick", 1], [501, "Snare", 1], [502, "Ton", 2]]);
  assert.deepEqual(card.subarray(0x1000, old.length), old.subarray(0x1000), "the samples that were there stay");
  assert.deepEqual(page.errors, []);
});

test("the sound output is open only while a sound plays", async () => {
  const page = await h.page();
  await page.goto(`${h.url}#sample-editor`);
  await page.evaluate(() => {
    window.outputs = [];
    window.AudioContext = class extends window.AudioContext { constructor(...args) { super(...args); window.outputs.push(this); } };
  });
  const outputs = state => page.waitForFunction(want => window.outputs.map(o => o.state).join() === want, state);
  await pick(page, "Ton.wav", tone(1));
  await outputs("");
  for (let i = 0; i < 2; i++) {
    await page.click("#cee-edit-play");
    await outputs("running");
    await outputs("suspended");
  }
  assert.deepEqual(page.errors, []);
});

test("a sound goes onto the emulator's card, whose folders are made, and the emulator starts anew after the question", async t => {
  const fake = await fakeService(new URL(h.url).origin);
  t.after(() => fake.server.close());
  const page = await h.page();
  await page.goto(`${h.url}#emu=${fake.port}:${TOKEN}`);
  fake.broadcast("status", { state: "running", booted: true, device_ms: 5000, speed: 1 });
  await page.click("#cee-tab-sample-editor");
  await pick(page, "Ton.wav", tone(1));
  await way(page, "emulator");
  await page.click("#cee-save-go");
  await page.getByRole("dialog", { name: "Emulator neu starten?" }).getByRole("button", { name: "Neu starten" }).waitFor();
  assert.equal(fake.seen.start, null, "nothing starts before the answer");
  const card = Uint8Array.from(fake.card.own["KORG/blechtribe/Sample/e2sSample.all"]);
  assert.deepEqual(parseSampleFile(card).samples.map(s => [s.slot, s.name, s.channels]), [[500, "Ton", 2]]);
  await Promise.all([page.waitForResponse(r => new URL(r.url()).pathname === "/start"), page.getByRole("button", { name: "Neu starten" }).click()]);
  assert.deepEqual(fake.seen.start, {});
  assert.deepEqual(page.errors, []);
});

test("a blue that is full says so before anything is written; a sample can still be replaced", async () => {
  const page = await h.page({ device: true });
  await page.goto(`${h.url}?card&blue#device`);
  await page.evaluate(() => window.__ceeStubReady);
  const full = file(Object.fromEntries(Array.from({ length: BLUE_MAX }, (_, i) => [FIRST_USER + i, `S${i + 1}`])));
  await page.evaluate(([n, b]) => window.__ceeCard.set(n, Uint8Array.from(b)), [SAMPLE_FILE, Array.from(full)]);
  await connectReal(page);
  await page.click("#cee-tab-sample-editor");
  await pick(page, "Ton.wav", tone(1));
  await way(page, "device");
  await page.locator("#cee-save-note", { hasText: String(BLUE_MAX) }).waitFor();
  assert.equal(await page.locator("#cee-save-go").isDisabled(), true);
  await page.selectOption("#cee-save-slot", String(FIRST_USER));
  assert.equal(await page.locator("#cee-save-go").isDisabled(), false);
  assert.deepEqual(page.errors, []);
});

test("the catalogue keeps a sound over a restart; it can be named, edited and deleted there", async () => {
  const page = await open(125, 8);
  await way(page, "sounds");
  await page.locator("#app-toasts .cee-toast", { hasText: "Mein Track ist im Katalog." }).waitFor();
  await page.goto(`${h.url}#sample-catalog`);
  await page.reload();
  const card = page.locator("#cee-sounds-list li");
  await card.waitFor();
  assert.match(await card.textContent(), /Mein Track.*8,0 s · 125 BPM/);
  assert.deepEqual(await severeViolations(page), []);
  await page.getByRole("button", { name: "Mein Track umbenennen" }).click();
  await page.getByRole("dialog").locator("input").fill("Beat");
  await page.getByRole("dialog").getByRole("button", { name: "Umbenennen" }).click();
  await page.getByRole("button", { name: "Beat löschen" }).waitFor();
  await card.getByRole("button", { name: "Bearbeiten" }).click();
  await page.locator("#cee-edit-result").waitFor();
  assert.equal(await page.locator("#cee-edit-name").textContent(), "Beat.wav");
  await page.click("#cee-tab-sample-catalog");
  await page.getByRole("button", { name: "Beat löschen" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Löschen" }).click();
  await page.locator("#cee-sounds-none", { hasText: "Editor öffnen" }).waitFor();
  assert.equal(await card.count(), 0);
  assert.deepEqual(page.errors, []);
});

test("a file that holds no audio is refused with a toast and the upload field stays", async () => {
  const page = await h.page();
  await page.goto(`${h.url}#sample-editor`);
  assert.equal(await page.locator("#cee-edit-other").isVisible(), false);
  await page.setInputFiles("#cee-edit-file", h.file("bad.wav", new Uint8Array(5000)));
  await page.locator("#app-toasts .cee-toast[data-kind=error]", { hasText: "bad.wav" }).waitFor();
  assert.equal(await page.locator("#cee-sample-editor .ui-dropzone").isVisible(), true);
  assert.equal(await page.locator("#cee-edit-result").isVisible(), false);
  assert.equal(await page.locator("#cee-edit-name").textContent(), "Editor");
});

test("the sound's name is the title; another one takes its place, after a question when something was changed", async () => {
  const page = await open(125, 10);
  const title = page.locator("#cee-sample-editor h1");
  assert.equal(await title.textContent(), "Mein Track.wav");
  const swapTo = async (name, bytes) => {
    const [chooser] = await Promise.all([page.waitForEvent("filechooser"), page.click("#cee-edit-other")]);
    await chooser.setFiles(h.file(name, bytes));
  };
  await swapTo("bad.wav", new Uint8Array(5000));
  await page.locator("#app-toasts .cee-toast[data-kind=error]", { hasText: "bad.wav" }).waitFor();
  assert.equal(await title.textContent(), "Mein Track.wav", "a file that does not open leaves the track as it was");
  assert.equal(await page.locator("#cee-edit-result").isVisible(), true);
  await drag(page, 0.2, 0.5);
  await page.click("#cee-edit-cut");
  const second = toWav16(drumTrack(100, 10, 1));
  await swapTo("Zweiter.wav", second);
  await page.getByRole("dialog").getByRole("button", { name: "Abbrechen" }).click();
  assert.equal(await title.textContent(), "Mein Track.wav");
  await swapTo("Zweiter.wav", second);
  await page.getByRole("dialog").getByRole("button", { name: "Verwerfen" }).click();
  await page.locator("#cee-edit-name", { hasText: "Zweiter.wav" }).waitFor();
  await page.locator("#cee-edit-result").waitFor();
  assert.ok(Math.abs(Number(await page.inputValue("#cee-edit-bpm")) - 100) < 0.3);
  assert.deepEqual(page.errors, []);
});
